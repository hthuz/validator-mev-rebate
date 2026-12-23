#!/usr/bin/env python3
"""
Test script to demonstrate the new instruction parsing capabilities
"""
import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sandwich.transaction_parser import TransactionParser
from sandwich.parser_instructions import InstructionParser


def main():
    print("\n" + "="*70)
    print("INSTRUCTION PARSER DEMONSTRATION")
    print("="*70)

    # Load temp.json
    temp_json_path = Path(__file__).parent.parent.parent / "ref" / "temp.json"
    with open(temp_json_path, 'r') as f:
        tx = json.load(f)

    # Parse
    parser = TransactionParser()
    parsed = parser.parse_transaction(tx)

    print(f"\nTransaction: {parsed['signature'][:32]}...")
    print(f"Slot: {parsed['slot']}")
    print(f"Success: {parsed['success']}")

    # Summary
    print(f"\n{'='*70}")
    print("PARSING SUMMARY")
    print(f"{'='*70}")
    print(f"Token transfers: {parsed['num_token_transfers']}")
    print(f"SOL transfers: {parsed['num_sol_transfers']}")
    print(f"Instructions: {parsed['num_instructions']}")
    print(f"Total instructions: {parsed['num_instructions']}")

    # Instruction statistics
    instr_parser = InstructionParser()
    stats = instr_parser.get_statistics(parsed['instructions'])

    print(f"\n{'='*70}")
    print("INSTRUCTION STATISTICS")
    print(f"{'='*70}")
    print(f"Total instructions: {stats['total']}")
    print(f"  Outer: {stats['outer']}")
    print(f"  Inner (CPI): {stats['inner']}")
    print(f"  Parsed: {stats['parsed']}")
    print(f"  Unparsed: {stats['unparsed']}")
    print(f"  Built-in programs: {stats['builtin']}")
    print(f"  DEX programs: {stats['dex']}")

    print(f"\nBy program:")
    for prog, count in sorted(stats['by_program'].items()):
        print(f"  {prog}: {count}")

    # Detailed instruction list
    print(f"\n{'='*70}")
    print("INSTRUCTION EXECUTION TRACE")
    print(f"{'='*70}")

    for i, instr in enumerate(parsed['instructions'], 1):
        indent = "  " if instr.is_inner else ""
        inner_marker = f" [inner:{instr.inner_index}]" if instr.is_inner else ""
        stack_marker = f" h={instr.stack_height}" if instr.stack_height else ""
        parsed_marker = " ✓" if instr.is_parsed else " ✗"

        print(f"{i:2d}. {indent}{instr.instruction_name}{inner_marker}{stack_marker}{parsed_marker}")
        print(f"    {indent}Program: {instr.program_id[:16]}...")
        print(f"    {indent}Accounts: {len(instr.accounts)}")

        if instr.args:
            print(f"    {indent}Args: {instr.args}")

        if instr.data and not instr.is_parsed:
            print(f"    {indent}Data: {instr.data[:32]}... (unparsed)")

    # Show instruction tree
    print(f"\n{'='*70}")
    print("INSTRUCTION HIERARCHY")
    print(f"{'='*70}")

    tree = instr_parser.get_instruction_tree(parsed['instructions'])
    for i, outer_instr in enumerate(tree['outer']):
        print(f"\n[{i}] {outer_instr.instruction_name}")
        print(f"    Program: {outer_instr.program_name}")
        print(f"    Accounts: {len(outer_instr.accounts)}")

        # Find inner instructions for this outer instruction
        inner_instrs = [
            instr for instr in parsed['instructions']
            if instr.is_inner and instr.outer_index == outer_instr.outer_index
        ]

        if inner_instrs:
            print(f"    Inner instructions ({len(inner_instrs)}):")
            for inner in inner_instrs:
                print(f"      └─ {inner.instruction_name}")

    print("\n" + "="*70)
    print("✓ DEMONSTRATION COMPLETE")
    print("="*70 + "\n")


if __name__ == "__main__":
    main()
