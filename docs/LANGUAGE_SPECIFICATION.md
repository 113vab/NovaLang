# LensC Language Specification

**LensC** (`.lc`) is a statically typed, block-scoped, C-like educational programming language designed specifically for **NovaLang**. Its syntax and semantics are intentionally clear, unambiguous for recursive-descent parsing, and rich enough to demonstrate lexical scanning, AST construction, scoped semantic analysis, three-address intermediate code, compiler optimizations, target assembly generation, and sandboxed execution.

---

## 1. Program Structure

A LensC program consists of zero or more global variable/constant declarations and one or more function definitions. Execution always starts at a required `main` function with signature `int main()`.

```c
// Example LensC program
const int LIMIT = 5;

int square(int n) {
    return n * n;
}

int main() {
    int i = 1;
    int sum = 0;
    while (i <= LIMIT) {
        sum = sum + square(i);
        i = i + 1;
    }
    print("Total sum:");
    print(sum);
    return 0;
}
```

---

## 2. Lexical Elements

### 2.1 Character Set & Whitespace
- Source files use UTF-8 text; identifiers and keywords are ASCII.
- Whitespace characters (`' '`, `'\t'`, `'\r'`, `'\n'`) separate tokens and track exact 1-based `line` and `column` positions (tabs advance column by 1 character index to match Monaco Editor column coordinates).

### 2.2 Comments
- **Single-line comment**: `//` through the end of the current line (`\n` or EOF).
- **Multi-line comment**: `/*` through the matching `*/` (non-nested).
- Comments are skipped during token emission (not passed to the parser), though an **unterminated `/*` block comment** produces a Phase 1 lexical error.

### 2.3 Keywords (Reserved Words)
Keywords are case-sensitive and cannot be used as identifiers:

```text
int     float   bool    char    string  void
const   if      else    while   for     return
break   continue        print   true    false
```

### 2.4 Identifiers
- Must begin with an ASCII letter (`a-z`, `A-Z`) or underscore (`_`), followed by zero or more letters, digits (`0-9`), or underscores (`_`).
- Pattern: `[A-Za-z_][A-Za-z0-9_]*` (provided the lexeme is not a reserved keyword).

### 2.5 Literals

| Type | Syntax | Examples | Lexical Error Conditions |
| :--- | :--- | :--- | :--- |
| `int` | `[0-9]+` | `0`, `42`, `1024` | Trailing identifier characters like `12abc`; integer overflow outside signed 64-bit range |
| `float` | `[0-9]+\.[0-9]+` | `3.14`, `0.5` | Multiple decimal points (`1.2.3`), trailing dot without fraction (`12.`), leading dot (`.5`) |
| `bool` | `true` \| `false` | `true`, `false` | — |
| `char` | `'([^'\\\n]|\\[nt\\\'0])'` | `'a'`, `'\n'`, `'\''` | Unterminated `'a`, empty `''`, multi-character `'ab'`, unknown escape `'\q'` |
| `string` | `"([^"\\\n]|\\[nt\\"0])*"` | `"hello"`, `"x = \n"` | Unterminated `"hello`, raw newline inside string, unknown escape sequence |

### 2.6 Operators and Delimiters

**Operators:**
- Arithmetic: `+`, `-`, `*`, `/`, `%`
- Relational: `==`, `!=`, `<`, `<=`, `>`, `>=`
- Logical: `&&`, `||`, `!`
- Assignment: `=`

**Delimiters / Punctuators:**
- `(`, `)`, `{`, `}`, `;`, `,`

**Invalid Characters:**
Any character not valid in a token or comment (e.g., `@`, `$`, `#`, `?`, `~`, single `&`, single `|`) produces a Phase 1 **Unexpected Character** lexical error with exact coordinates.

---

## 3. Operator Precedence & Associativity

Listed from **highest** precedence (tightest binding) to **lowest**:

| Precedence | Category | Operators | Associativity | Operand Types | Result Type |
| :---: | :--- | :--- | :--- | :--- | :--- |
| 1 | Primary / Call | `(...)`, `ident(args)` | Left-to-right | — | Function return / expr type |
| 2 | Unary | `-`, `+`, `!` | Right-to-left | `-`/`+`: `int`/`float`; `!`: `bool` | Same as operand |
| 3 | Multiplicative | `*`, `/`, `%` | Left-to-right | `*`,`/`: `int`/`float`; `%`: `int` only | Widened numeric (`float` if either is `float`, else `int`) |
| 4 | Additive | `+`, `-` | Left-to-right | `int`/`float` (or `+` for `string` concatenation? Optional—see §5.1) | Widened numeric |
| 5 | Relational | `<`, `<=`, `>`, `>=` | Left-to-right | `int`/`float`, `char` (same-type) | `bool` |
| 6 | Equality | `==`, `!=` | Left-to-right | Numeric (`int`/`float`), `bool`, `char`, `string` | `bool` |
| 7 | Logical AND | `&&` | Left-to-right | `bool`, `bool` | `bool` |
| 8 | Logical OR | `||` | Left-to-right | `bool`, `bool` | `bool` |
| 9 | Assignment | `=` | Right-to-left (statement-level in LensC) | Compatible target & value | Assigned type |

---

## 4. Formal Grammar in EBNF

The following EBNF uses standard notation:
- `::=` defines a production rule
- `[ ... ]` denotes an optional group (0 or 1)
- `{ ... }` denotes repetition (0 or more)
- `|` denotes alternation
- Terminal literals are enclosed in double quotes `"..."`, and lexical terminal classes are written in `UPPERCASE`.

```ebnf
program         ::= { top_level_decl } EOF ;

top_level_decl  ::= function_decl
                  | const_decl
                  | var_decl ;

(* Declarations & Functions *)
type_spec       ::= "int" | "float" | "bool" | "char" | "string" ;
return_type     ::= type_spec | "void" ;

const_decl      ::= "const" type_spec IDENT "=" expression ";" ;
var_decl        ::= type_spec IDENT [ "=" expression ] ";" ;

function_decl   ::= return_type IDENT "(" [ param_list ] ")" block ;
param_list      ::= param { "," param } ;
param           ::= type_spec IDENT ;

(* Statements *)
block           ::= "{" { statement } "}" ;

statement       ::= var_decl
                  | const_decl
                  | if_stmt
                  | while_stmt
                  | for_stmt
                  | return_stmt
                  | print_stmt
                  | break_stmt
                  | continue_stmt
                  | assign_or_expr_stmt
                  | block ;

if_stmt         ::= "if" "(" expression ")" block [ "else" ( if_stmt | block ) ] ;
while_stmt      ::= "while" "(" expression ")" block ;
for_stmt        ::= "for" "(" [ for_init ] ";" [ expression ] ";" [ for_update ] ")" block ;

for_init        ::= type_spec IDENT "=" expression
                  | IDENT "=" expression ;
for_update      ::= IDENT "=" expression ;

return_stmt     ::= "return" [ expression ] ";" ;
print_stmt      ::= "print" "(" [ arg_list ] ")" ";" ;
break_stmt      ::= "break" ";" ;
continue_stmt   ::= "continue" ";" ;

(* Disambiguated LL(1) assignment vs. expression statement using 1-token lookahead *)
assign_or_expr_stmt ::= IDENT "=" expression ";"
                      | expression ";" ;

(* Expressions *)
expression      ::= logic_or ;
logic_or        ::= logic_and { "||" logic_and } ;
logic_and       ::= equality { "&&" equality } ;
equality        ::= relational { ( "==" | "!=" ) relational } ;
relational      ::= additive { ( "<" | "<=" | ">" | ">=" ) additive } ;
additive        ::= multiplicative { ( "+" | "-" ) multiplicative } ;
multiplicative  ::= unary { ( "*" | "/" | "%" ) unary } ;
unary           ::= ( "-" | "+" | "!" ) unary
                  | primary ;

primary         ::= INT_LITERAL
                  | FLOAT_LITERAL
                  | BOOL_LITERAL
                  | CHAR_LITERAL
                  | STRING_LITERAL
                  | IDENT [ "(" [ arg_list ] ")" ]
                  | "(" expression ")" ;

arg_list        ::= expression { "," expression } ;
```

### Grammar Design Notes
1. **Unambiguous LL(1) / LL(2)**: Every statement begins with a distinct leading keyword (`int`, `const`, `if`, `while`, `for`, `return`, `print`, `break`, `continue`, `{`), except `IDENT` which uses 1-token lookahead (`=` vs. `(` or operator) to distinguish assignment from expression statements.
2. **Dangling-Else Elimination**: Requiring `{ ... }` blocks on `if`, `else`, `while`, and `for` (while permitting `else if (...) { ... }` chaining) eliminates the classic dangling-else ambiguity and keeps error recovery crisp.

---

## 5. Type System & Semantic Rules

### 5.1 Data Types & Coercion
- **Primitive Types**: `int` (64-bit signed integer, range `[-9223372036854775808, 9223372036854775807]`), `float` (64-bit IEEE-754 float), `bool` (`true`/`false`), `char` (single ASCII character), `string` (immutable text literal/value).
- **Runtime Integer & Floating-Point Arithmetic Semantics**:
  - Integer division (`/`) truncates toward zero (C-style), and modulo (`%`) satisfies `a == (a / b) * b + (a % b)`.
  - Runtime signed 64-bit integer overflow or underflow (e.g., `9223372036854775807 + 1`, `-9223372036854775808 / -1`, or unary `-` on `-9223372036854775808`) does **not** wrap or widen to arbitrary precision; `LensVM` traps deterministically with `RUN004: Runtime Integer Overflow`.
  - Floating-point operations that produce `NaN` or `±Infinity` trap deterministically in `LensVM` with `RUN005: Non-Finite Floating-Point Result`.
- **`void`**: Permitted **only** as a function return type; variables, parameters, and constants cannot have type `void`.
- **Implicit Widening**: `int` widens implicitly to `float` in:
  - Assignments to a `float` variable/constant (`float x = 5;`)
  - Function arguments/returns expecting `float` when given `int`
  - Binary arithmetic (`+`, `-`, `*`, `/`) and comparisons (`<`, `<=`, `>`, `>=`, `==`, `!=`) where one operand is `int` and the other is `float` (represented explicitly in TAC as `INT_TO_FLOAT`).
- **Disallowed Implicit Conversions**:
  - `float` -> `int` (lossy narrowing is a semantic **Type Mismatch** error)
  - `bool` <-> `int` (C-style truthiness of integers is rejected; conditions must be strictly `bool`)
  - `char` <-> `int` or `string`
  - `string` with arithmetic operators (`-`, `*`, `/`, `%`); `+` on two `string` values is allowed for concatenation (`"a" + "b"`), while `"a" + 1` is a **Type Mismatch** error.
- **Modulo (`%`)**: Both operands must be `int`. Using `%` on `float`, `bool`, `char`, or `string` is a semantic error.

### 5.2 Scoping & Symbol Table Rules
1. **Hierarchical Lexical Scopes**:
   - `global` scope holds global `const`/`var` declarations and function signatures.
   - Each `function` creates a function scope containing its parameters.
   - Each `{ ... }` block (and `for (...)` header) creates a nested child scope.
2. **Redeclaration**: Declaring two symbols with the same name in the **same scope** is a semantic error (`SEM002: Duplicate Declaration`).
3. **Shadowing**: Declaring a variable in an inner block scope with the same name as an outer block variable is permitted and resolves to the innermost enclosing declaration (recorded distinctly in the Symbol Table).
4. **Undeclared Identifier**: Referencing any variable or function not visible in the current scope chain is a semantic error (`SEM001: Undeclared Identifier`).
5. **Initialization Before Use**: Reading a local/global variable that was declared without an initializer (`int x;`) before it has been assigned a value is flagged as a semantic error (`SEM006: Uninitialized Variable`).
6. **Immutability (`const`)**:
   - A `const` declaration **must** have an initializer expression (enforced by grammar).
   - Reassigning a `const` variable anywhere is a semantic error (`SEM007: Assignment to Constant`).

### 5.3 Functions & Control Flow Rules
1. **Entry Point**: Every compilable program must define `int main()` with 0 parameters (`SEM010: Missing Main Function` / `SEM011: Invalid Main Signature`).
2. **Function Calls**:
   - Calling a non-function identifier is an error (`SEM008: Not Callable`).
   - Argument count and argument types must match the function's parameter list (`SEM009: Argument Mismatch`).
   - Calling a `void` function inside a value-requiring expression (e.g., `int x = log();`) is a type error.
3. **Return Statements**:
   - `return;` without an expression in a non-`void` function is a semantic error.
   - `return expr;` in a `void` function is a semantic error.
   - Non-`void` functions must guarantee a `return` statement along all execution paths (`SEM012: Missing Return Statement`).
4. **Loop Statements**:
   - `break;` and `continue;` may only appear lexically inside a `while` or `for` loop (`SEM013: Invalid Loop Control Statement`).
5. **Compile-Time Zero Divisor Check**:
   - Literal division/modulo by zero (`x / 0`, `x % 0`, `x / 0.0`) is caught during semantic analysis (`SEM014: Division by Zero`). Dynamic division by a variable that evaluates to `0` at runtime is trapped cleanly by `LensVM`.

### 5.4 Built-in `print(...)` Statement
- `print(expr1, expr2, ...);` accepts zero or more expressions of type `int`, `float`, `bool`, `char`, or `string` (cannot print `void` values).
- Outputs values sequentially separated by a single space and followed by a newline (`\n`) to the execution console.

---

## 6. Sample Programs (Valid & Invalid Reference)

### Valid Showcase (Demonstrates All 6 Phases + Optimizations)
```c
int factorial(int n) {
    if (n <= 1) {
        return 1;
    }
    return n * factorial(n - 1);
}

int main() {
    const int BASE = 2 + 3;      // Constant folding -> 5
    int x = BASE * 2;            // Constant propagation -> 10
    int unused = 999;            // Dead code elimination candidate
    int fact = factorial(BASE);  // Function call + recursion

    print("BASE =", BASE);
    print("x =", x);
    print("5! =", fact);
    return 0;
}
```

### Representative Error Triggers Across Phases
- **Phase 1 (Lexical)**: `int x = 10 @ 2;` (`LEX001` Unexpected character `@`) or `string s = "unclosed;` (`LEX002` Unterminated string literal).
- **Phase 2 (Syntax)**: `int x = 10` missing `;` (`SYN001` Missing semicolon) or `if (x > 0) x = 1;` missing `{` (`SYN002` Expected block).
- **Phase 3 (Semantic)**: `int x = "hello";` (`SEM003` Type mismatch), `y = 5;` undeclared (`SEM001`), `break;` outside loop (`SEM013`).
- **Runtime (LensVM)**: `int d = 0; print(10 / d);` (`RUN001` Division by zero at runtime) or unbounded recursion (`RUN002` Stack overflow / max call depth exceeded).
