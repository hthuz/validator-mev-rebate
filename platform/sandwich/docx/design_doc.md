# Design Doc: Execution-Trace Temporal Heterogeneous Graph for Solana Sandwich Detection

**Version:** v0.1  
**Status:** Initial Implementation  
**Project:** Solana Sandwich Attack Detection  
**Primary Goal:** Build an end-to-end pipeline from raw Solana transaction JSON to sandwich attack detection using an Execution-Trace Temporal Heterogeneous Graph.

---

## 1. Overview

### 1.1 Background

Existing Ethereum sandwich detection approaches commonly reconstruct token transfers and build transaction graphs based on address-to-address asset flows.

For example, SandWatch constructs a Token Transfer Graph, where nodes represent addresses and edges represent token transfers. It then applies a Dual-GNN to perform graph-level sandwich detection and node-level DEX classification.

Solana has a different transaction execution and account model:

1. Token balances are stored in Token Accounts rather than directly associated with wallet addresses.
2. A single transaction can invoke multiple programs through Cross-Program Invocation (CPI).
3. DEX swap operations generate multiple inner instructions, including SPL Token transfers and other program calls.
4. Temporary Token Accounts may be created, initialized, used, and closed within one transaction.
5. Transaction Signer, Token Account Owner, and Token Transfer Authority are not necessarily the same entity.

Consequently, a graph based only on Token Transfers cannot fully represent Solana transaction execution semantics.

### 1.2 Proposed Approach

We propose an **Execution-Trace Temporal Heterogeneous Graph (ET-THG)**.

The graph explicitly represents:

- Transaction nodes.
- Instruction nodes, including outer instructions and CPI instructions.
- Program nodes.
- Wallet and Authority nodes.
- Token Account nodes.
- Token Mint nodes.
- DEX Pool nodes.

The graph captures both asset flows and execution relationships.

The complete pipeline is:

```text
Raw Solana Transaction JSON
          |
          v
Transaction Parser
          |
          v
Execution Trace Reconstruction
          |
          v
Token Transfer & Account Lifecycle Extraction
          |
          v
DEX Swap Reconstruction
          |
          v
Temporal Heterogeneous Graph Construction
          |
          v
Candidate Graph Generation
          |
          v
Heterogeneous GNN
          |
          v
Sandwich Attack Prediction
```

### 1.3 Design Principles

**P1. Preserve execution information.** Do not reduce a transaction to its token transfers. Preserve instruction sequence, CPI relationships, program IDs, and account roles.

**P2. Separate parsing from protocol-specific decoding.** SPL Token operations should be parsed by a generic parser. DEX-specific logic should be implemented through adapters.

**P3. Preserve raw data and provenance.** Every normalized event must be traceable to its original instruction, transaction, and account.

**P4. Use explicit entity types.** Wallet, Token Account, Mint, Pool, Program, Transaction, and Instruction must not be merged into one generic address node.

**P5. Build a working baseline before optimization.** The initial implementation prioritizes correctness and an end-to-end working pipeline over sophisticated graph models or advanced detection rules.

**P6. Unknown information must remain unknown.** Do not infer missing account ownership, execution parents, token amounts, or transaction ordering without evidence.

---

## 2. Scope of Initial Implementation

### 2.1 MVP Goals

The first implementation should support:

| Component | Initial Scope |
|---|---|
| Input | Solana RPC transaction JSON |
| Transaction Format | jsonParsed, with raw JSON compatibility for account resolution |
| Instruction Parsing | Outer Instructions + Inner Instructions |
| CPI Parsing | Program invocation, instruction order, stack height |
| Token Operations | SPL Token transfers and basic account lifecycle |
| DEX Support | PumpSwap adapter first |
| Swap Reconstruction | Normalize input, output, pool, trader and fees |
| Graph | Execution-Trace Temporal Heterogeneous Graph |
| Graph Framework | PyTorch Geometric |
| Detection | Graph-level binary classification |
| Model | Initial relation-aware heterogeneous GNN |
| Data Storage | JSONL for intermediate records; PyG serialization for graphs |

### 2.2 Non-Goals for MVP

Do not implement the following in the initial version:

- Full support for every Solana DEX.
- Mempool and Jito Bundle ingestion.
- Cross-chain analysis.
- Complex attacker wallet clustering.
- Advanced Positive-Unlabeled learning.
- Online incremental training.
- Sophisticated cross-Slot attack detection.
- Complex Transformer-based architectures.

These can be added after the basic pipeline works.

### 2.3 Important Constraint

A single transaction cannot establish whether a sandwich attack occurred.

The provided `temp.json` is a single-transaction fixture. It should be used to validate transaction parsing, execution trace reconstruction, Swap extraction, and graph construction.

Actual sandwich detection requires multiple transactions from the same Pool and Token Pair, together with their transaction ordering and relevant account relationships.

---

## 3. Project Architecture

Use Python as the initial implementation language.

Recommended stack:

- Python 3.11+
- Pydantic: typed intermediate data structures.
- PyTorch: model implementation.
- PyTorch Geometric: heterogeneous graph representation.
- NumPy: numerical feature processing.
- pytest: unit and integration tests.
- PyYAML: configuration.

Proposed project structure:

```text
solana-sandwich-detector/
│
├── configs/
│   ├── parser.yaml
│   ├── dex_adapters.yaml
│   ├── graph.yaml
│   └── model.yaml
│
├── data/
│   ├── raw/
│   │   └── transactions/
│   ├── parsed/
│   │   ├── transactions.jsonl
│   │   ├── execution_traces.jsonl
│   │   ├── transfers.jsonl
│   │   └── swaps.jsonl
│   ├── graphs/
│   └── labels/
│
├── src/
│   └── solana_sandwich/
│       │
│       ├── schemas/
│       │   ├── transaction.py
│       │   ├── instruction.py
│       │   ├── transfer.py
│       │   ├── account.py
│       │   ├── swap.py
│       │   └── graph.py
│       │
│       ├── parser/
│       │   ├── account_keys.py
│       │   ├── instruction_parser.py
│       │   ├── cpi_parser.py
│       │   ├── token_parser.py
│       │   ├── account_lifecycle.py
│       │   └── balance_parser.py
│       │
│       ├── dex/
│       │   ├── base.py
│       │   ├── registry.py
│       │   └── pumpswap.py
│       │
│       ├── reconstruction/
│       │   └── swap_builder.py
│       │
│       ├── graph/
│       │   ├── candidate_builder.py
│       │   ├── graph_builder.py
│       │   ├── feature_builder.py
│       │   └── graph_serializer.py
│       │
│       ├── detector/
│       │   ├── dataset.py
│       │   ├── model.py
│       │   ├── trainer.py
│       │   ├── inference.py
│       │   └── metrics.py
│       │
│       ├── cli.py
│       └── config.py
│
├── tests/
│   ├── fixtures/
│   │   └── pumpswap_sell.json
│   ├── parser/
│   ├── dex/
│   ├── reconstruction/
│   ├── graph/
│   └── detector/
│
├── scripts/
│
├── requirements.txt
└── README.md
```

If an existing repository already has an established structure, adapt these module boundaries rather than creating duplicate implementations.

---

# 4. Phase 1: Raw Transaction Parsing & Execution Trace Reconstruction

**Objective:** Convert a raw Solana transaction JSON into a normalized transaction and execution trace.

This phase is the foundation of the entire project.

Do not implement GNN or advanced detection logic in this phase.

## 4.1 Input Data

Initial input is a JSON object returned by Solana RPC `getTransaction` or a full transaction obtained through `getBlock`.

The parser must support:

- `transaction.message.accountKeys`
- `transaction.message.instructions`
- `transaction.signatures`
- `meta.innerInstructions`
- `meta.logMessages`
- `meta.preTokenBalances`
- `meta.postTokenBalances`
- `meta.preBalances`
- `meta.postBalances`
- `meta.computeUnitsConsumed`
- `meta.fee`
- `meta.err`
- `slot`
- `transactionIndex`
- `blockTime`
- `version`

The provided `temp.json` should be the first mandatory parser fixture.

## 4.2 Account Key Resolution

Implement `AccountKeyResolver`.

Responsibility:

Resolve all account references into actual Solana public keys.

Support two formats:

**Parsed Account Keys**

```json
{
  "pubkey": "...",
  "signer": true,
  "writable": true,
  "source": "transaction"
}
```

**Raw Account Keys**

```json
[
  "...",
  "..."
]
```

For versioned transactions, resolve Address Lookup Table addresses using loaded account information.

The final account-key representation should be:

```python
class ResolvedAccount:
    index: int
    pubkey: str
    signer: bool
    writable: bool
    source: str
```

The index must remain consistent with the RPC metadata's `accountIndex` and instruction account references.

Do not silently ignore unresolved account indices.

## 4.3 Transaction Normalization

Define:

```python
class ParsedTransaction:
    signature: str
    slot: int
    block_time: int | None
    transaction_index: int | None
    version: str | int | None

    fee: int
    compute_units_consumed: int | None
    status: str

    fee_payer: str | None
    signers: list[str]
    account_keys: list[ResolvedAccount]

    instructions: list
    token_transfers: list
    account_lifecycle_events: list

    pre_token_balances: list
    post_token_balances: list

    parsing_quality: dict
```

Use raw integer amounts for all token quantities.

Do not use floating-point `uiAmount` as the authoritative token amount.

## 4.4 Instruction Parsing

Implement `InstructionParser`.

Both outer and inner instructions should be represented as normalized instruction records.

```python
class InstructionRecord:
    instruction_id: str
    signature: str

    top_level_index: int
    inner_index: int | None

    program_id: str
    program_name: str | None

    instruction_type: str | None
    instruction_data: str | None

    accounts: list[str]

    stack_height: int | None
    parent_instruction_id: str | None

    is_cpi: bool
    decoded: bool
```

Important implementation requirements:

1. Outer instructions are obtained from `transaction.message.instructions`.
2. Inner instructions are grouped by `meta.innerInstructions[].index`.
3. The inner group index identifies the outer instruction that triggered the CPI.
4. Preserve the original execution order.
5. Use `stackHeight` to reconstruct the invocation hierarchy where available.
6. Use `logMessages` to supplement program invocation and instruction-type information.
7. Unknown instructions must still be retained.

The initial implementation does not need to decode every DEX instruction.

It must, however, preserve program IDs, account references, instruction data, sequence, and stack information.

If the exact parent of a CPI instruction cannot be determined, preserve its sequence and mark the parent as unknown rather than inventing a relationship.

## 4.5 Token Transfer Extraction

Implement `TokenTransferParser`.

Initially support:

- SPL Token Program.
- Token-2022 Program.
- Transfer.
- TransferChecked.

The parser should recognize parsed instructions and support raw instruction decoding where required.

Normalized output:

```python
class TokenTransfer:
    transfer_id: str
    signature: str

    source: str
    destination: str

    mint: str
    amount_raw: str
    decimals: int | None

    authority: str | None
    token_program: str

    top_level_index: int
    instruction_id: str

    transfer_type: str
    stack_height: int | None
```

Each transfer must retain a reference to the instruction that generated it.

Important:

A System Program SOL transfer is not automatically an SPL Token transfer.

For example, when wrapping SOL:

```text
System Transfer
       |
       v
WSOL Token Account
       |
       v
SyncNative
       |
       v
SPL Token Transfer
```

The SOL funding operation and the subsequent Token transfer must not be double-counted as two independent swap transfers.

Preserve the original native SOL movement separately from WSOL token movement.

## 4.6 Token Account Lifecycle

Implement `TokenAccountLifecycleParser`.

Recognize:

- CreateAccount.
- CreateAssociatedTokenAccount.
- CreateIdempotent.
- InitializeAccount.
- InitializeAccount2.
- InitializeAccount3.
- CloseAccount.
- Approve.
- ApproveChecked.
- Revoke.

Output events should describe:

```text
TokenAccount
   |
   +-- created
   |
   +-- initialized
   |
   +-- authority assigned
   |
   +-- delegated (if applicable)
   |
   +-- closed
```

Capture:

- Token Account address.
- Mint.
- Owner authority.
- Delegate authority, when known.
- Creation and closure instruction IDs.
- Whether the account existed before the transaction.
- Whether it exists after the transaction.

Do not assume that a Token Account with a short lifetime is necessarily malicious. Lifecycle information is a model feature, not an attack label.

## 4.7 Balance Reconstruction

Implement `BalanceParser`.

Parse pre/post balances and produce:

```python
class BalanceDelta:
    account: str
    mint: str

    owner: str | None
    pre_amount: str | None
    post_amount: str | None
    delta_amount: str | None

    decimals: int | None
    confidence: str
```

Use `accountIndex` to identify the relevant Token Account.

Missing pre/post entries must not automatically be interpreted as zero.

When an account is created or closed in the transaction, its initial or final zero balance can only be inferred when supported by lifecycle and execution evidence.

Use balance deltas to validate transfer extraction.

## 4.8 Parsing Quality

The parser must produce explicit quality flags:

```json
{
  "account_keys_resolved": true,
  "inner_instructions_available": true,
  "stack_height_coverage": true,
  "token_balance_coverage": true,
  "instruction_decode_coverage": 0.85,
  "unknown_program_count": 2
}
```

These fields will help distinguish model errors from incomplete parsing.

## 4.9 Phase 1 Acceptance Criteria

Using `temp.json`:

- Recover transaction signature, slot and transaction index.
- Recover the PumpSwap outer instruction at index 3.
- Recover the DEX Program ID.
- Extract all three `transferChecked` operations under that instruction.
- Recover their source, destination, mint, authority and exact raw amounts.
- Identify the temporary WSOL Token Account `DqTh...`.
- Identify its creation, initialization and closure operations.
- Correctly parse pre/post Token Account balances.
- Preserve the CPI relationship and execution sequence as far as the source metadata supports.
- Pass unit tests for both successful and incomplete transactions.

Expected transfer amounts from the fixture:

| Transfer | Mint | Raw Amount |
|---|---|---:|
| DqTh → DiPpr | WSOL | 128022176 |
| DoKYL → 5ZCaj | Gio Token | 14175129006 |
| DoKYL → BGYg | Gio Token | 7105328 |

The latter two transfers must remain separate because they represent different asset destinations.

**Deliverable:** A normalized `ParsedTransaction` and its corresponding execution trace, serializable to JSONL.

---

# 5. Phase 2: DEX Adapter & Swap Reconstruction

**Objective:** Convert low-level instructions and token transfers into a unified Swap representation.

## 5.1 Why a DEX Adapter Is Needed

Different DEX programs have different:

- Program IDs.
- Instruction discriminators.
- Instruction serialization formats.
- Account layouts.
- Pool and Vault structures.
- Fee mechanisms.

However, their underlying token movements can be normalized.

Use two parsing layers:

```text
Generic Transaction Parser
         |
         v
SPL Token Transfer Extraction
         |
         v
DEX Adapter
         |
         v
Normalized SwapRecord
```

The generic parser should not contain protocol-specific account-index rules.

## 5.2 Adapter Interface

Define:

```python
class DexAdapter:

    def supports(self, program_id: str) -> bool:
        ...

    def decode_instruction(self, instruction, context):
        ...

    def identify_pool(self, instruction, context):
        ...

    def reconstruct_swap(
        self,
        instruction,
        transfers,
        balance_deltas
    ):
        ...
```

A registry should select the adapter based on the invoked Program ID.

## 5.3 PumpSwap Adapter

Implement PumpSwap as the first supported protocol.

Use the official PumpSwap instruction/IDL definitions to decode:

- Sell and Buy instruction discriminators.
- User.
- Pool.
- Base Mint.
- Quote Mint.
- User Token Accounts.
- Pool Vaults.
- Fee-related accounts.

Avoid hardcoding a generic account index mapping shared across different DEXs.

Keep protocol account layouts versioned and configurable.

## 5.4 Unified Swap Schema

```python
class SwapRecord:
    swap_id: str
    signature: str

    slot: int
    transaction_index: int | None

    dex_program_id: str
    dex_name: str

    pool: str

    user_authority: str | None
    signers: list[str]

    input_mint: str
    input_amount_raw: str

    output_mint: str
    output_amount_net_raw: str | None
    output_amount_gross_raw: str | None

    fees: list

    related_token_accounts: list[str]
    related_instruction_ids: list[str]

    decode_status: str
    confidence: str
```

Keep the following concepts separate:

- Transaction Signers.
- Token Account Owner.
- Transfer Authority.
- DEX Swap User.

They must not be treated as interchangeable.

## 5.5 Swap Reconstruction Rules

The adapter should:

1. Identify the DEX swap instruction.
2. Decode the instruction's account roles.
3. Identify the Pool and relevant Vaults.
4. Associate relevant inner SPL Token transfers.
5. Match input transfers to Pool deposits.
6. Match output transfers to user receipts.
7. Identify fee transfers when their destinations and roles are known.
8. Cross-check with pre/post balance changes.
9. Produce a normalized SwapRecord.

For output amounts, preserve both user net receipts and gross pool outflows when the data supports both.

Do not assume that every transfer occurring within a DEX invocation is a swap input or output.

## 5.6 Phase 2 Acceptance Criteria

For the provided transaction:

- Recognize PumpSwap.
- Decode the Sell instruction.
- Identify the Pool and token pair.
- Reconstruct the input and output Token movements.
- Preserve fee transfers separately.
- Match the normalized Swap amounts against the raw Transfer events and balance deltas.
- Unknown DEX instructions must be retained but not incorrectly classified as Swap records.

**Deliverable:** `swaps.jsonl`, containing normalized SwapRecord objects.

---

# 6. Phase 3: Execution-Trace Temporal Heterogeneous Graph

**Objective:** Construct the proposed graph representation from normalized transactions and swaps.

This is the central data-modeling component of the project.

## 6.1 Node Types

The initial graph includes seven node types.

| Node Type | Description | Main Features |
|---|---|---|
| Transaction | One blockchain transaction | Slot, index, fee, CU, execution status |
| Instruction | An outer or CPI instruction | Program ID, instruction type, stack height, sequence |
| Wallet | Signer or identified wallet authority | Signer status, historical activity |
| TokenAccount | SPL Token Account | Mint, authority, lifecycle, balance information |
| Mint | Token mint | Decimals, token program, asset category |
| Pool | DEX liquidity pool | DEX type, token pair, pool activity |
| Program | Invoked Solana program | Program category, historical invocation frequency |

Do not merge different node types just because they share a public key string.

Node identifiers must be namespaced:

```text
transaction:<signature>
instruction:<instruction_id>
wallet:<pubkey>
token_account:<pubkey>
mint:<pubkey>
pool:<pubkey>
program:<pubkey>
```

## 6.2 Edge Types

The following relations should be implemented initially.

| Relation | Source → Destination | Meaning |
|---|---|---|
| OWNS | Wallet → TokenAccount | Account ownership |
| DELEGATES | Wallet → TokenAccount | Delegated authority |
| HAS_MINT | TokenAccount → Mint | Token type |
| SIGNS | Wallet → Transaction | Transaction signer |
| SWAP_USER | Wallet → Transaction | Identified swap user |
| HAS_INSTRUCTION | Transaction → Instruction | Instruction membership |
| INVOKES | Instruction → Program | Program invocation |
| CPI_CALL | Instruction → Instruction | Parent-child CPI relationship |
| USES_ACCOUNT | Instruction → Entity | Referenced account and its role |
| TRANSFERS | TokenAccount → TokenAccount | Token transfer |
| TRANSFER_SOURCE | Instruction → TokenAccount | Transfer source |
| TRANSFER_DESTINATION | Instruction → TokenAccount | Transfer destination |
| SWAP_POOL | Transaction → Pool | Pool used in Swap |
| HAS_VAULT | Pool → TokenAccount | Pool Vault |
| PAIR_MINT | Pool → Mint | Pool Token Pair |
| NEXT_TX | Transaction → Transaction | Temporal transaction ordering |

The `USES_ACCOUNT` relation should retain account position, signer status, writable status, and the account role when known.

The `TRANSFERS` relation should preserve:

- Raw amount.
- Mint.
- Decimals.
- Transfer authority.
- Transfer type.
- Instruction sequence.
- CPI depth.

Every transfer edge must retain provenance pointing to its originating instruction.

## 6.3 Execution Trace Modeling

Each transaction should have an execution subgraph:

```text
Transaction
    |
    +-- Instruction 0: Create ATA
    |       |
    |       +-- CPI: Token Program
    |       |
    |       +-- CPI: System Program
    |
    +-- Instruction 1: System Transfer
    |
    +-- Instruction 2: SyncNative
    |
    +-- Instruction 3: PumpSwap Sell
    |       |
    |       +-- CPI: SPL Token Transfer
    |       |
    |       +-- CPI: SPL Token Transfer
    |       |
    |       +-- CPI: SPL Token Transfer
    |
    +-- Instruction 4: CloseAccount
```

This representation must preserve both:

1. Execution relationships between instructions.
2. Asset flow relationships between Token Accounts.

The graph should be capable of expressing that multiple Token Transfers were generated by one DEX execution.

## 6.4 Temporal Modeling

Transactions must be ordered using:

```text
Slot
  |
  +-- Transaction Index
```

For transactions in the same Slot, use `transactionIndex` or the original block position.

Do not use `blockTime` as the sole intra-Slot ordering mechanism.

When transaction index information is unavailable:

- Preserve Slot information.
- Mark intra-Slot order as unknown.
- Do not fabricate directional `NEXT_TX` edges.

Each temporal edge should contain:

```python
class TemporalEdge:
    slot_gap: int
    transaction_index_gap: int | None
    time_gap_ms: int | None
    ordering_confidence: str
```

The first implementation can focus on transactions within the same Slot. Make the Slot window configurable so that cross-Slot graph construction can be introduced later.

## 6.5 Node Features

Initial feature design:

**Transaction**

- Fee.
- Compute Units Consumed.
- Slot.
- Transaction Index.
- Number of outer instructions.
- Number of CPI instructions.
- Number of Token Transfers.
- Number of unique Programs.
- Execution success.

**Instruction**

- Instruction category.
- Program category.
- Top-level instruction index.
- Inner instruction index.
- Stack Height.
- Is CPI.
- Number of referenced accounts.
- Whether decoding succeeded.

**Wallet**

- Is signer.
- Is fee payer.
- Historical transaction frequency.
- Historical Swap frequency.
- Number of associated Token Accounts.

**Token Account**

- Is ATA.
- Token Program.
- Creation and closure information.
- Temporary-account indicator.
- Is delegated.
- Historical balance/activity features.

**Mint**

- Decimals.
- Token Program.
- Wrapped native token indicator.
- Asset category when available.

**Pool**

- DEX Program.
- Token Pair.
- Historical Swap frequency.
- Historical liquidity/activity features when available.

**Program**

- Program category.
- Invocation frequency.
- Program type.

Historical statistics must only use information available before the target observation to avoid temporal leakage.

## 6.6 Graph Serialization

Use PyTorch Geometric `HeteroData` as the initial graph representation.

The serialized result must include:

- Node features by node type.
- Edge index by relation type.
- Edge attributes where applicable.
- Mapping from graph node indices to original entities.
- Original transaction signatures.
- Instruction provenance.
- Graph schema version.
- Feature schema version.

Do not rely on the PyG object alone for interpretability. Store a companion JSON metadata file mapping every graph element back to the original public keys and instructions.

## 6.7 Phase 3 Acceptance Criteria

Given one normalized SwapRecord:

- Create Transaction, Instruction, Wallet, TokenAccount, Mint, Pool and Program nodes wherever evidence exists.
- Create ownership and mint relations.
- Create instruction invocation and CPI relations wherever supported.
- Create transfer edges with correct amounts and mint.
- Represent temporary Token Account lifecycle.
- Preserve execution ordering.
- Serialize the graph and successfully deserialize it.
- Verify all graph entities have valid provenance.

**Deliverable:** A complete heterogeneous execution graph for an individual transaction and a serialized graph format suitable for multi-transaction composition.

---

# 7. Phase 4: Temporal Candidate Graph Generation

**Objective:** Compose individual transaction graphs into local temporal graphs suitable for Sandwich Detection.

## 7.1 Graph Sample Definition

The model should not initially classify the entire Solana blockchain as a single graph.

Instead, define a local candidate graph around a DEX Pool and a Token Pair.

A graph sample contains:

```text
Candidate Graph
    |
    +-- Transaction F
    |
    +-- Transaction V
    |
    +-- Transaction B
    |
    +-- Related Instruction Nodes
    |
    +-- Related Wallet Nodes
    |
    +-- Related Token Accounts
    |
    +-- Pool and Mint Nodes
```

The candidate can contain additional unrelated swaps within the same local window.

This is important because a sandwich attack does not necessarily consist of three consecutive transactions.

## 7.2 Candidate Generation

Implement `CandidateBuilder`.

Initial grouping key:

```python
(
    pool_address,
    canonical_mint_pair
)
```

Use a configurable Slot window and neighboring Swap count.

Initial configuration:

```yaml
candidate:
  window_slots: 1
  min_swap_transactions: 3
  max_neighbor_swaps: 8
  deduplicate_overlapping_candidates: true
```

Suggested algorithm:

1. Sort SwapRecords using Slot and transaction index.
2. Group transactions by Pool and canonical Token Pair.
3. Generate a local candidate window around each potential focal Swap.
4. Include nearby transactions from the same Pool and Token Pair.
5. Retain their associated execution subgraphs.
6. Deduplicate candidates with identical transaction signature sets.

Do not require the same Signer for the first and last transaction as a hard candidate-generation condition.

Otherwise, the pipeline will lose potentially valuable examples involving different signers or intermediate asset transfers.

Candidate generation is intended to balance recall and graph size, not make the final attack decision.

## 7.3 Labels

Define a separate label file:

```json
{
  "candidate_id": "candidate_001",
  "label": 1,
  "label_source": "verified",
  "confidence": "high",
  "transaction_roles": {
    "signature_front": "front_run",
    "signature_victim": "victim",
    "signature_back": "back_run"
  }
}
```

Unlabeled candidates must not automatically become negative training samples.

Possible label sources include public attack datasets, independently verified cases, and manual annotations.

## 7.4 Phase 4 Acceptance Criteria

- Multiple transaction graphs can be merged.
- Pool and Mint nodes are correctly shared across transactions.
- Transaction nodes remain distinct.
- Temporal edges correctly reflect observed ordering.
- Candidates are generated using configurable windows.
- Duplicate candidate graphs are removed.
- Labels are stored independently of graph features.

**Deliverable:** A candidate graph dataset ready for GNN training.

---

# 8. Phase 5: GNN Detection Baseline

**Objective:** Build a working heterogeneous GNN that performs graph-level Sandwich Detection.

Do not start with an overly sophisticated architecture.

## 8.1 Model Architecture

Initial model:

`EdgeAwareHeterogeneousGNN`

Recommended components:

```text
Heterogeneous Graph
        |
        v
Node Type-specific Encoders
        |
        v
Relation-aware Message Passing
        |
        v
Graph-level Pooling
        |
        v
MLP Classification Head
        |
        v
P(Sandwich Attack)
```

Use two or three relation-aware message-passing layers initially.

Each node type should have its own feature encoder.

Each edge relation should have a relation-specific message function.

Conceptually:

\[
m_{u \rightarrow v}^{(r)}
=
\phi_r(h_u,h_v,e_{uv})
\]

\[
h_v^{(l+1)}
=
\operatorname{UPDATE}
\left(
h_v^{(l)},
\operatorname{AGG}_{r}
\left(m_{u\rightarrow v}^{(r)}\right)
\right)
\]

Where:

- \(r\) denotes the edge relation.
- \(h_u,h_v\) are node representations.
- \(e_{uv}\) represents edge attributes.
- `AGG` aggregates messages across relations.

Use graph pooling over Transaction nodes and related execution entities.

The graph-level prediction is:

\[
P(y=1 \mid G)
=
\sigma(\operatorname{MLP}(\operatorname{Pool}(G)))
\]

## 8.2 Detection Objective

Initial task:

Binary graph classification.

```text
0 = Benign Candidate
1 = Sandwich Attack Candidate
```

The model should output:

```json
{
  "candidate_id": "candidate_001",
  "prediction": 1,
  "probability": 0.93
}
```

Keep an optional transaction-role prediction interface for future extension:

- Front-run.
- Victim.
- Back-run.
- Benign.

However, transaction-role training can be postponed until sufficient role-labeled data is available.

## 8.3 Training

Implement:

- Dataset loader.
- Chronological train/validation/test split.
- Model training.
- Checkpoint saving.
- Inference.
- Evaluation metrics.

Important:

Do not use random splitting alone.

Use chronological splitting so that test candidates come from later Slots than training candidates.

Add an unseen-wallet evaluation where feasible to measure whether the model learns transaction behavior rather than memorizing attacker addresses.

## 8.4 Metrics

Evaluate:

- Precision.
- Recall.
- F1.
- PR-AUC.
- ROC-AUC.
- False Positives per 1,000 candidates.
- Inference latency.

For highly imbalanced attack datasets, PR-AUC and false-positive rate are particularly important.

## 8.5 Phase 5 Acceptance Criteria

- Model loads the serialized heterogeneous graphs.
- Model forward pass succeeds.
- Training runs with labeled candidate graphs.
- Checkpoints can be saved and restored.
- Inference returns graph-level attack probability.
- Metrics are reproducible from a fixed test split.

**Deliverable:** A runnable baseline training and inference pipeline.

Note: A meaningful detection score requires a labeled dataset. The single provided JSON fixture validates parsing and graph construction, not classifier accuracy.

---

# 9. Phase 6: End-to-End Integration

**Objective:** Connect every module into a reproducible command-line pipeline.

Recommended commands:

```bash
# 1. Parse raw transactions
python -m solana_sandwich.cli parse \
    --input data/raw/transactions/ \
    --output data/parsed/

# 2. Reconstruct normalized Swaps
python -m solana_sandwich.cli build-swaps \
    --input data/parsed/ \
    --output data/parsed/swaps.jsonl

# 3. Build temporal candidate graphs
python -m solana_sandwich.cli build-graphs \
    --input data/parsed/swaps.jsonl \
    --output data/graphs/

# 4. Train GNN
python -m solana_sandwich.cli train \
    --graph-dir data/graphs/ \
    --labels data/labels/ \
    --output checkpoints/

# 5. Run inference
python -m solana_sandwich.cli predict \
    --graph-dir data/graphs/ \
    --checkpoint checkpoints/best.pt \
    --output results/predictions.jsonl
```

The exact CLI framework is an implementation choice, but each stage must also be callable independently.

Intermediate outputs should be persisted so that debugging one phase does not require rerunning all previous phases.

---

# 10. Data Quality, Correctness and Important Edge Cases

The implementation must explicitly handle the following cases.

| Case | Required Behavior |
|---|---|
| Unknown Program | Preserve instruction; do not discard |
| Missing Inner Instructions | Mark incomplete execution trace |
| Missing Stack Height | Preserve sequence; avoid fabricated parent |
| Versioned Transactions | Resolve loaded account addresses |
| Temporary Token Account | Preserve lifecycle even if absent from final balances |
| Token-2022 | Distinguish Token Program IDs and transfer variants |
| WSOL | Separate native SOL movement from SPL transfer |
| Multiple Fees | Preserve separate transfer destinations |
| Transaction Failure | Mark failed; exclude from confirmed realized-attack dataset |
| Missing Transaction Index | Do not fabricate intra-Slot ordering |
| Missing Owner | Keep ownership unknown |
| Delegate Authority | Distinguish delegate from Token Account owner |
| Token Amount | Use integer raw amount, never float as source of truth |

Failed transactions may be retained for future attempted-attack research, but should not be treated as successful on-chain asset movements.

---

# 11. Phase-wise Development Plan

The Coding Agent must implement the system incrementally.

| Phase | Task | Main Deliverable | Acceptance |
|---|---|---|---|
| 1 | Raw Transaction Parsing | ParsedTransaction + ExecutionTrace | `temp.json` parsed correctly |
| 2 | DEX Adapter | PumpSwap SwapRecord | Swap amounts and Pool recovered |
| 3 | Heterogeneous Graph | PyG graph | All node and edge relations validated |
| 4 | Candidate Generation | Multi-transaction graph dataset | Temporal composition works |
| 5 | GNN Detection | Trainable graph classifier | End-to-end training and inference |
| 6 | Pipeline Integration | CLI + reproducible workflow | Full pipeline executes |

Do not proceed to the next phase until the previous phase passes its unit and integration tests.

---

# 12. Testing Strategy

The provided `temp.json` must be stored as the first permanent fixture:

```text
tests/fixtures/pumpswap_sell.json
```

Each phase needs unit tests and integration tests.

### Parser Tests

- Account key resolution.
- Signer identification.
- Outer instruction parsing.
- Inner instruction parsing.
- CPI ordering.
- SPL Token TransferChecked parsing.
- Balance differences.
- Temporary account lifecycle.
- WSOL wrapping.
- Missing metadata handling.

### DEX Tests

- PumpSwap Sell decoding.
- Pool account identification.
- Token pair identification.
- Fee transfer extraction.
- Swap amount validation.
- Unsupported instruction handling.

### Graph Tests

- Node type correctness.
- Edge type correctness.
- Account ownership mapping.
- CPI parent-child mapping.
- Transfer edge attributes.
- Temporal ordering.
- Graph serialization and deserialization.
- Provenance consistency.

### Detector Tests

- Graph dataset loading.
- Forward pass.
- Training loop.
- Checkpoint restoration.
- Prediction output.
- Evaluation metrics.

---

# 13. Future Extensions (Not Part of MVP)

The architecture should leave room for the following improvements.

### 13.1 Advanced Account Relationship Learning

- Wallet clustering.
- Signer-changing attack detection.
- Delegate-based authority tracking.
- Cross-wallet asset-flow relationships.

### 13.2 More DEX Adapters

Extend the adapter registry to support Raydium, Meteora and other protocols without changing the generic transaction parser or graph schema.

### 13.3 Temporal Graph Learning

- Cross-Slot attack detection.
- Longer observation windows.
- Temporal attention.
- Historical account behavior.
- Dynamic liquidity pool state.

### 13.4 Advanced Detection

- Multi-task learning.
- Transaction role classification.
- Positive-Unlabeled learning.
- Hard-negative mining.
- Attack intent recognition.

### 13.5 Real-time Detection

- RPC block ingestion.
- Streaming graph construction.
- Jito Bundle integration.
- Incremental GNN inference.
- Model monitoring and threshold calibration.

---

# 14. Coding Agent Instructions

Follow these implementation rules throughout development.

1. **Inspect before implementing.** Inspect the existing repository, dependency versions, and available data structures before creating modules.
2. **Work phase by phase.** Do not implement the entire pipeline in one step.
3. **Define schemas first.** Every module should consume and return typed normalized objects.
4. **Keep raw provenance.** Every Transfer, Swap, and graph relation should be traceable to the original transaction and instruction.
5. **Avoid protocol-specific logic in generic parsers.** DEX-specific knowledge belongs inside adapters.
6. **Write tests alongside code.** `temp.json` is the first mandatory integration fixture.
7. **Do not silently skip data.** Unknown instructions, missing metadata, and incomplete traces must be recorded explicitly.
8. **Do not fabricate labels.** Candidate patterns are not automatically confirmed attacks.
9. **Do not optimize prematurely.** Correctness and end-to-end reproducibility take priority.
10. **Report completion clearly.** At the end of each phase, report implemented modules, tests passed, remaining limitations, and the exact command to execute the phase.

### First Coding Task

Start with Phase 1 only.

The first implementation milestone is:

**Given `tests/fixtures/pumpswap_sell.json`, produce a normalized transaction JSON containing the outer instructions, inner CPI instructions, SPL Token transfers, Token Account lifecycle events, and pre/post balance information.**

Do not implement the DEX adapter, graph construction, or GNN until this output is correct and covered by tests.

---

# 15. References

1. Wu et al., *SandWatch: Towards Detecting Sandwich Attacks in Ethereum Using a Dual-Task Graph Neural Network*, ACM Transactions on the Web, November 2026. User-provided reference paper.
2. Solana Developer Documentation: [Transaction Structure](https://solana.com/developers/docs/core/transactions/transaction-structure).
3. Solana Developer Documentation: [Transaction Introspection](https://solana.com/developers/docs/core/transactions/transaction-introspection).
4. Solana Developer Documentation: [RPC JSON Structures](https://solana.com/developers/docs/rpc/json-structures).
5. Solana Developer Documentation: [getTransaction](https://solana.com/developers/docs/rpc/http/gettransaction).
6. Solana Developer Documentation: [Transfer Tokens](https://solana.com/developers/docs/tokens/basics/transfer-tokens).
7. PumpSwap program instruction definitions and IDL, to be used when implementing the PumpSwap adapter.

**End of Design Doc.**