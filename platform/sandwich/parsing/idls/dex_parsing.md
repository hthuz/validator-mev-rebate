# Solana Transaction Instruction Parsing 流程说明

## 1. 输入与输出

**输入：**
1. Solana Transaction JSON：包含 transaction 的 instructions，每条 instruction 包含 `programId`、`accounts`、`data` 等字段。
2. IDL：描述对应 Solana Program 支持的 instruction、discriminator、accounts 和 arguments。

**输出：**

对 Transaction 中的每条 instruction 进行解析，得到：
- `program_id`：Program 地址。
- `instruction_name`：指令名称。
- `accounts`：账户名称与实际账户地址的映射。
- `args`：指令参数及其解析值。
- `decode_status`：解析是否成功。
- `decode_error`：解析失败原因（如果有）。

## 2. 解析流程

### Step 1：提取 Transaction Instructions

从 Transaction JSON 中提取 instructions。

每条 instruction 独立解析，获取：
- `programId`
- `accounts`
- `data`
- `stackHeight`（如果存在）

其中：
- `programId` 用于确定当前 instruction 对应的 Program。
- `accounts` 是该 instruction 使用的账户地址列表。
- `data` 包含 instruction 类型标识和序列化参数。

### Step 2：匹配 IDL

根据 instruction 的 `programId`，找到对应的 IDL。

如果没有匹配的 IDL，则无法继续进行基于 IDL 的解析。

### Step 3：解码 Instruction Data

对 `data` 进行 Base58 解码，得到原始字节数组。

Instruction Data 通常由两部分组成：

```text
+----------------------+----------------------+
|    Discriminator     |    Arguments         |
+----------------------+----------------------+
|    前 8 bytes        |    剩余 bytes        |
+----------------------+----------------------+
```

- Discriminator：用于标识具体的 instruction 类型。
- Arguments：按照 IDL 定义的参数顺序进行 Borsh 序列化。

### Step 4：识别 Instruction 类型

读取解码结果的前 8 bytes，与 IDL 中各 instruction 的 discriminator 逐一比较。

找到匹配项后，获取：
- instruction name
- instruction accounts 定义
- instruction args 定义

如果没有匹配项，则标记为未知 instruction。

### Step 5：解析 Instruction Arguments

根据匹配到的 instruction 定义，读取 IDL 中的 `args` 字段。

按照参数声明顺序，从 Discriminator 后面的字节开始依次解析。

解析规则由 IDL 中的类型决定，例如：

| IDL 类型 | 解析方式 |
|---|---|
| u8 / u16 / u32 / u64 | 按对应字节长度解析 Little Endian 整数 |
| i8 / i16 / i32 / i64 | 按对应字节长度解析 Little Endian 有符号整数 |
| bool | 解析为布尔值 |
| Pubkey | 解析为 32 bytes 公钥 |
| String | 先读取长度，再读取 UTF-8 字符串 |
| Vec | 先读取元素数量，再依次解析元素 |
| Option | 读取标记位，判断是否存在值 |
| defined | 根据 IDL 中对应的自定义类型定义继续解析 |

对于 struct、enum 等自定义类型，需要递归读取其字段或变体定义，并按照 Borsh 规则解析。

解析完成后，将参数名称与解析值对应，形成结构化的 `args`。

同时检查参数字节是否满足 IDL 定义的长度和结构要求。若存在缺失字段、数据长度异常或类型不匹配，应标记解析失败，不能臆造参数值。

### Step 6：解析 Instruction Accounts

根据 Step 4 匹配到的 instruction，读取其 `accounts` 定义。

将 IDL 中的账户声明与 Transaction instruction 中的 `accounts` 数组按照顺序进行映射。

例如：

IDL：

```json
{
  "accounts": [
    {"name": "pool"},
    {"name": "user"},
    {"name": "global_config"}
  ]
}
```

Transaction：

```json
{
  "accounts": [
    "PoolAddress",
    "UserAddress",
    "GlobalConfigAddress"
  ]
}
```

解析结果：

```json
{
  "pool": "PoolAddress",
  "user": "UserAddress",
  "global_config": "GlobalConfigAddress"
}
```

如果 IDL 存在嵌套账户组、动态账户或 `remaining_accounts`，需要根据实际账户定义处理，不能简单假设所有账户都能一一对应。

### Step 7：生成 Instruction Parsing 结果

将前面解析得到的信息组合起来，形成统一的 instruction parsing 结果。

例如：

```json
{
  "program_id": "ProgramAddress",
  "instruction_name": "buy",
  "accounts": {
    "pool": "PoolAddress",
    "user": "UserAddress"
  },
  "args": {
    "base_amount_out": "1000000",
    "max_quote_amount_in": "2000000"
  },
  "decode_status": "SUCCESS",
  "decode_error": null
}
```

如果解析过程中出现异常，则保留能够确认的信息，并明确标记失败状态和错误原因。

## 3. 整体流程

```text
Input:
  Transaction JSON + IDL
          |
          v
  Extract Instructions
          |
          v
  Get Instruction Program ID
          |
          v
  Match Program ID with IDL
          |
          v
  Base58 Decode Instruction Data
          |
          v
  Extract First 8 Bytes
          |
          v
  Match Discriminator with IDL
          |
          v
  Identify Instruction Definition
          |
          +---------------------------+
          |                           |
          v                           v
  Parse Instruction Args      Map Instruction Accounts
  Based on Borsh Types        Based on IDL Account Order
          |                           |
          +-------------+-------------+
                        |
                        v
             Generate Parsing Result
                        |
                        v
                   Output
```

**最终目标：** 给定一份 Transaction JSON 和对应 IDL，能够将原始 instruction 解析成可读的结构化结果，包括 instruction 类型、参数和账户映射。