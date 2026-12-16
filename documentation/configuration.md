# Bor Configuration Guide

Bor uses a TOML configuration file located at `~/.config/bor.conf`.
A different file can be given with `bor --config PATH`, and individual options
can be overridden on the command line with `bor --set section.option=value`
(repeatable; values use TOML syntax, e.g. `--set general.max_messages=200`).

Unknown or misspelled sections and options are ignored, and Bor lists each one
in a warning notification when it starts. If the file cannot be parsed at all
(a TOML syntax error), Bor uses the built-in defaults and says so the same way.

## Configuration Sections

### [general]

General application settings.

```toml
[general]
# Maximum number of messages to display in message list
max_messages = 400

# Message list date column (strftime formats):
# messages from earlier years
date_format = "%Y-%m-%d %H:%M"

# messages from earlier this year
short_date_format = "%m/%d"

# today's messages
time_format = "%H:%M"

# Textual UI theme
theme = "textual-dark"
```

`theme` accepts any registered Textual theme (for example `textual-dark`, `textual-light`, `nord`, `gruvbox`, `dracula`).

### [folders]

Maildir folder paths relative to the mu root maildir.

```toml
[folders]
inbox = "/INBOX"
archive = "/Archive"
drafts = "/Drafts"
sent = "/Sent"
trash = "/Trash"
```

### [smtp]

SMTP server settings for sending email.

```toml
[smtp]
server = "smtp.example.com"
port = 587
username = "user@example.com"
# Password can be stored here or in system keyring
# password = "your-password"
use_tls = true
use_starttls = true
```

`use_starttls = true` connects in plain text and upgrades with STARTTLS (usually
port 587); it takes precedence over `use_tls`. With `use_starttls = false`,
`use_tls = true` uses implicit TLS (SMTPS, usually port 465), and setting both to
false sends unencrypted. Bor logs in only when `username` is set and a password
is found; there is no interactive password prompt.

For security, it's recommended to store your password in the system keyring:

```bash
# Using Python keyring
python -c "import keyring; keyring.set_password('bor-email', 'user@example.com', 'your-password')"
```

### [identity]

Your email identity settings.

```toml
[identity]
name = "Your Name"
email = "user@example.com"
organization = "Your Organization"
signature = """
--
Your Name
Your Organization
"""
```

`email` is also used to leave yourself out of reply-all recipients and to detect
replies to your own sent messages. `organization` is accepted but not currently
used (no `Organization:` header is added).

### [colors]

Message list colors. Values are Rich styles: a color name (`blue`,
`dark_orange`, `orange1`, ...), a hex color (`"#ff8c00"`), optionally with
modifiers such as `italic` or `underline`. Rows are always drawn bold.

```toml
[colors]
# Unread messages (default: "blue")
unread = "blue"

# Flagged messages; takes precedence over unread (default: "dark_orange")
important = "dark_orange"
```

A value Rich cannot parse (e.g. `orange`; Rich's name is `orange1`) is replaced
by the default, with a warning at startup.

The options `marked`, `header` and `quoted` are also accepted but currently have
no effect (marked messages are shown with `display.flag_marked` instead). Note
the key is `important`, not `flagged`.

### [sync]

External synchronization command.

```toml
[sync]
# mbsync example
command = "mbsync -a"

# offlineimap example
# command = "offlineimap"

# Several commands need an explicit shell
# command = "sh -c 'mbsync work && mbsync personal'"
```

The command is split with shell-style quoting and run directly, **not through a
shell**, so `&&`, pipes, redirection and `~`/variable expansion only work inside
an explicit `sh -c '...'`. There is no need to run `mu index` yourself: after a
successful sync Bor runs `mu index`, refreshes the message list and closes the
Sync tab.

### [threading]

Threading display settings.

```toml
[threading]
enabled = true
indicator = "↳"
```

`enabled` sets the initial state (toggle with `T`). `indicator` is accepted but
currently unused: threads are drawn with `├`, `└` and `│` tree lines.

### [display]

Message list display settings.

```toml
[display]
# Column widths
date_width = 12
from_width = 20
flags_width = 6

# Flag symbols
flag_unread = "●"
flag_replied = "↩"
flag_forwarded = "→"
flag_flagged = "⚑"
flag_attachment = "📎"
flag_marked = "𝐌"
flag_encrypted = "🔒"
flag_signed = "✓"
```

The column layout is fixed (flags, date, from, subject; the subject takes the
remaining width). The options `columns` and `subject_width` are accepted but
currently ignored, as are `flag_encrypted` and `flag_signed`, which are not
shown in the flags column.

### [html]

HTML email rendering settings.

```toml
[html]
# Directory for temporary HTML files created by "view in browser" (V key).
# Defaults to the system temp directory when unset.
# Useful when the system temp dir (/tmp) is restricted by browser security policies.
# browser_tmp_dir = "~/tmp/bor"
```

HTML-only messages are converted to text with `html2text` when it is installed
(`pip install bormail[html]`), otherwise with a simple built-in tag stripper.
The options `renderer` and `open_links_in_browser` are accepted but currently
ignored.

### [attachments]

Attachment handling settings.

```toml
[attachments]
# Default directory for saving attachments
save_directory = "~/Downloads"

# Preview images inline with the kitty graphics protocol (requires kitty)
use_kitty_icat = true

# Force kitty graphics support even when TERM is not xterm-kitty
force_kitty_support = false
```

Non-PNG images are converted for preview with Pillow (`pip install bormail[images]`)
or, failing that, ImageMagick's `convert`.

### [llm]

The LLM assistant (`Ctrl+A` in the message index) uses any OpenAI-compatible chat API
with tool calling; the default is [OpenRouter](https://openrouter.ai). It needs
the `openai` package: `pip install 'bormail[llm]'`.

```toml
[llm]
# API key. If empty, the OPENROUTER_API_KEY environment variable is used, then the
# system keyring (service "bor-llm", user "api_key").
api_key = "sk-or-..."

# Model id at the provider (OpenRouter ids look like "vendor/model")
model = "moonshotai/kimi-k2.6"

# Any OpenAI-compatible endpoint, e.g. "http://localhost:11434/v1" for Ollama
base_url = "https://openrouter.ai/api/v1"

# Your notes for the model, appended to its instructions: a glossary of
# abbreviations, your roles, what your folders hold. Missing file = no notes.
context_file = "~/.config/bor/llm.md"

# Tool calls allowed while answering one question
max_tool_calls = 30

# The question Ctrl+S in the message index asks about the marked messages
summarize_prompt = "Summarize the marked messages and tell me which ones need a response from me."
```

The model can search and read mail and save new drafts in the configured Drafts
folder. Reading preserves message flags. Use `u` in the index to open Drafts
and review and send each message manually. The provider receives the text of
messages the model reads. Local attachment contents go directly into the draft.

The assistant can also write UTF-8 text to a path you name in your request.
Direct message exports copy the rendered headers and bodies locally. The
provider receives only the export status from that tool.

Search quality depends a lot on the model knowing your vocabulary. A notes file
such as

```markdown
- PDR = preliminary design review; LN2 = liquid nitrogen
- Mail from @lab.example.org is from my own group; "the review" means the annual program review
```

helps it search for what you mean.

### [aliases]

Text aliases for quick insertion in compose mode. Press the letter followed by Tab to expand it immediately. Tab after any other character opens an expansion picker; Enter inserts the selected expansion at the cursor, and Escape cancels.

```toml
[aliases]
r = "Best regards,"
t = "Thank you for your email."
k = "Kind regards,"
s = """Sincerely,
Your Name"""
```

### [email_aliases]

Email address aliases for quick addressing. Works like `.mailrc` aliases;
`alias name address` lines from `~/.mailrc` are merged in and win on conflicts.

```toml
[email_aliases]
john = "john.doe@example.com"
team = "alice@example.com, bob@example.com, charlie@example.com"
boss = "Jane Smith <jane.smith@example.com>"
```

## Complete Example

```toml
[general]
max_messages = 400
date_format = "%Y-%m-%d %H:%M"
short_date_format = "%m/%d"
time_format = "%H:%M"
theme = "textual-dark"

[folders]
inbox = "/INBOX"
archive = "/Archive"
drafts = "/Drafts"
sent = "/Sent"
trash = "/Trash"

[smtp]
server = "smtp.gmail.com"
port = 587
username = "myemail@gmail.com"
use_tls = true
use_starttls = true

[identity]
name = "John Doe"
email = "myemail@gmail.com"
signature = """
--
John Doe
Software Developer
"""

[colors]
unread = "blue"
important = "orange1"

[sync]
command = "mbsync -a"

[threading]
enabled = true
indicator = "↳"

[display]
columns = ["date", "from", "subject", "flags"]
flag_unread = "●"
flag_replied = "↩"
flag_attachment = "📎"

[html]
# browser_tmp_dir = "~/tmp/bor"

[aliases]
r = "Best regards,\nJohn"
t = "Thanks!"

[email_aliases]
work = "colleagues@company.com"
```

## Environment Variables

These are diagnostics rather than everyday settings; none of them have a config
file equivalent.

| Variable | Effect |
|----------|--------|
| `OPENROUTER_API_KEY` | API key for the LLM assistant when `[llm] api_key` is empty. |
| `BOR_NO_GC_TUNING` | Set to `1` to stop Bor from freezing the startup object graph and raising the garbage-collection thresholds after the inbox loads. The tuning trades a small amount of resident memory for shorter pauses; disable it when investigating memory growth, since the frozen generation is never rescanned. |
| `BORPROF_LOG` | Path for the UI latency profiler's log (default `/tmp/borprof.jsonl`). See `python -m bor.profiling` in [architecture.md](architecture.md#profiling). |
