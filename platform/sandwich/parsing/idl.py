"""
IDL-based instruction parsing for DEX programs

Flow (see idls/dex_parsing.md):
  1. locate the IDL by the instruction program id
  2. base58 decode the instruction data
  3. match the first 8 bytes (discriminator) against the IDL instructions
  4. decode the Borsh serialized arguments
  5. map the accounts by IDL account order

Programs without a matching IDL are not touched here.
"""
import json
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from log import setup_logger

logger = setup_logger(__name__)

DEFAULT_IDL_DIR = Path(__file__).parent / "idls"

SUCCESS = "SUCCESS"
FAILED = "FAILED"

BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_BASE58_INDEX = {char: idx for idx, char in enumerate(BASE58_ALPHABET)}

_INT_FORMATS = {
    "u8": "<B",
    "u16": "<H",
    "u32": "<I",
    "u64": "<Q",
    "i8": "<b",
    "i16": "<h",
    "i32": "<i",
    "i64": "<q",
    "f32": "<f",
    "f64": "<d",
}


class IdlDecodeError(ValueError):
    """Raised when instruction data does not match the IDL definition"""


@dataclass
class DecodedInstruction:
    """IDL parsing result of a single instruction"""
    program_id: str
    program_name: str
    instruction_name: str
    accounts: Dict[str, str] = field(default_factory=dict)
    remaining_accounts: List[str] = field(default_factory=list)
    args: Dict[str, Any] = field(default_factory=dict)
    decode_status: str = SUCCESS
    decode_error: Optional[str] = None


def decode_base58(data: str) -> bytes:
    """Decode a base58 string (raw instruction data) into bytes"""
    num = 0
    for char in data:
        index = _BASE58_INDEX.get(char)
        if index is None:
            raise ValueError(f"Invalid base58 character: {char}")
        num = num * 58 + index

    raw = num.to_bytes((num.bit_length() + 7) // 8, "big")
    leading_zeros = len(data) - len(data.lstrip("1"))
    return b"\x00" * leading_zeros + raw


def encode_base58(raw: bytes) -> str:
    """Encode bytes into a base58 string"""
    num = int.from_bytes(raw, "big")
    encoded = ""
    while num:
        num, remainder = divmod(num, 58)
        encoded = BASE58_ALPHABET[remainder] + encoded

    leading_zeros = len(raw) - len(raw.lstrip(b"\x00"))
    return "1" * leading_zeros + encoded


class _BorshReader:
    """Minimal Borsh reader driven by IDL type definitions"""

    def __init__(self, raw: bytes, types: Dict[str, Dict[str, Any]]):
        self.raw = raw
        self.offset = 0
        self.types = types

    def read(self, type_spec: Any) -> Any:
        if isinstance(type_spec, str):
            return self._read_primitive(type_spec)

        if "vec" in type_spec:
            return [self.read(type_spec["vec"]) for _ in range(self._read_length())]

        if "array" in type_spec:
            element_type, size = type_spec["array"]
            return [self.read(element_type) for _ in range(size)]

        if "option" in type_spec:
            return self.read(type_spec["option"]) if self._take(1)[0] else None

        if "defined" in type_spec:
            return self._read_defined(type_spec["defined"]["name"])

        raise IdlDecodeError(f"Unsupported IDL type: {type_spec}")

    def _read_length(self) -> int:
        return struct.unpack("<I", self._take(4))[0]

    def _read_primitive(self, name: str) -> Any:
        if name in _INT_FORMATS:
            fmt = _INT_FORMATS[name]
            return struct.unpack(fmt, self._take(struct.calcsize(fmt)))[0]

        if name in ("u128", "i128"):
            return int.from_bytes(self._take(16), "little", signed=name.startswith("i"))

        if name == "bool":
            return bool(self._take(1)[0])

        if name == "pubkey":
            return encode_base58(self._take(32))

        if name == "string":
            return self._take(self._read_length()).decode("utf-8")

        if name == "bytes":
            return self._take(self._read_length()).hex()

        raise IdlDecodeError(f"Unsupported primitive type: {name}")

    def _read_defined(self, name: str) -> Any:
        definition = self.types.get(name)
        if definition is None:
            raise IdlDecodeError(f"Unknown defined type: {name}")

        kind = definition.get("kind")
        if kind == "struct":
            return self._read_fields(definition.get("fields") or [])

        if kind == "enum":
            index = self._take(1)[0]
            variants = definition.get("variants") or []
            if index >= len(variants):
                raise IdlDecodeError(f"Enum variant index {index} out of range for {name}")
            variant = variants[index]
            return {variant["name"]: self._read_fields(variant.get("fields") or [])}

        raise IdlDecodeError(f"Unsupported type kind: {kind}")

    def _read_fields(self, fields: List[Any]) -> Any:
        values = {}
        unnamed = []
        for entry in fields:
            name, type_spec = _split_field(entry)
            value = self.read(type_spec)
            if name is None:
                unnamed.append(value)
            else:
                values[name] = value

        return values if values else unnamed

    def _take(self, size: int) -> bytes:
        end = self.offset + size
        if end > len(self.raw):
            raise IdlDecodeError(
                f"Unexpected end of data at offset {self.offset} (need {size} bytes)"
            )

        chunk = self.raw[self.offset:end]
        self.offset = end
        return chunk


def _split_field(entry: Any) -> Tuple[Optional[str], Any]:
    """IDL field entries can be named, a bare type string or a bare type node"""
    if isinstance(entry, str):
        return None, entry

    if "type" in entry:
        return entry.get("name"), entry["type"]

    return None, entry


class _IdlProgram:
    """Instruction/type index of a single IDL"""

    def __init__(self, idl: Dict[str, Any]):
        self.name = (idl.get("metadata") or {}).get("name") or idl.get("address")
        self.instructions = {
            bytes(instruction["discriminator"]): instruction
            for instruction in idl.get("instructions", [])
            if instruction.get("discriminator")
        }
        self.types = {
            type_definition["name"]: type_definition["type"]
            for type_definition in idl.get("types", [])
        }


class IdlInstructionParser:
    """Parse DEX instructions with the IDL registered for their program id"""

    _programs_cache: Dict[str, Dict[str, _IdlProgram]] = {}

    def __init__(self, idl_dir: Optional[Path] = None):
        self.idl_dir = Path(idl_dir) if idl_dir else DEFAULT_IDL_DIR
        self.programs = self._load_programs(str(self.idl_dir.resolve()))

    def _load_programs(self, cache_key: str) -> Dict[str, _IdlProgram]:
        if cache_key in self._programs_cache:
            return self._programs_cache[cache_key]

        programs = {}
        for idl_path in sorted(Path(cache_key).glob("*.json")):
            with open(idl_path) as f:
                idl = json.load(f)

            address = idl.get("address")
            if not address:
                logger.warning(f"IDL without address, skipped: {idl_path.name}")
                continue

            programs[address] = _IdlProgram(idl)

        logger.info(f"Loaded {len(programs)} IDLs from {cache_key}")
        self._programs_cache[cache_key] = programs
        return programs

    def has_idl(self, program_id: str) -> bool:
        return program_id in self.programs

    def parse(
        self,
        instruction: Dict[str, Any],
        account_keys: Optional[List[str]] = None
    ) -> Optional[DecodedInstruction]:
        """
        Decode a single instruction with its IDL

        Returns None when the program has no IDL or the discriminator is unknown,
        so callers can keep their original handling.
        """
        program_id = instruction.get('programId', '')
        program = self.programs.get(program_id)
        if program is None:
            return None

        data = instruction.get('data')
        if not isinstance(data, str) or not data:
            return None

        try:
            raw = decode_base58(data)
        except ValueError:
            return None

        definition = program.instructions.get(raw[:8])
        if definition is None:
            return None

        accounts, remaining_accounts = self._map_accounts(
            instruction, definition, account_keys or []
        )
        decoded = DecodedInstruction(
            program_id=program_id,
            program_name=program.name,
            instruction_name=definition["name"],
            accounts=accounts,
            remaining_accounts=remaining_accounts
        )

        reader = _BorshReader(raw[8:], program.types)
        try:
            for argument in definition.get("args", []):
                decoded.args[argument["name"]] = reader.read(argument["type"])
        except (IdlDecodeError, UnicodeDecodeError, struct.error) as e:
            decoded.decode_status = FAILED
            decoded.decode_error = str(e)

        return decoded

    def _map_accounts(
        self,
        instruction: Dict[str, Any],
        definition: Dict[str, Any],
        account_keys: List[str]
    ) -> Tuple[Dict[str, str], List[str]]:
        """Map IDL account names to addresses in declaration order"""
        addresses = []
        for account in instruction.get('accounts', []):
            if isinstance(account, int):
                if 0 <= account < len(account_keys):
                    addresses.append(account_keys[account])
            elif isinstance(account, str):
                addresses.append(account)

        names = [
            account.get('name')
            for account in definition.get("accounts", [])
        ]

        accounts = {
            name: address
            for name, address in zip(names, addresses)
            if name
        }
        return accounts, addresses[len(names):]
