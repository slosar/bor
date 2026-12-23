# Bor Architecture

This document describes the architecture of the Bor terminal email reader.

## Overview

Bor is a terminal-based email client built on:
- **mu** - Mail indexer and searcher for Maildir
- **Textual** - Modern TUI framework for Python

## Component Diagram

```
┌─────────────────────────────────────────────────────────┐
│                    BorApp (Textual)                     │
├─────────────────────────────────────────────────────────┤
│  ┌─────────────┐ ┌─────────────┐ ┌─────────────────┐   │
│  │   Header    │ │   Footer    │ │  TabbedContent  │   │
│  └─────────────┘ └─────────────┘ └─────────────────┘   │
│                                          │               │
│         ┌────────────────────────────────┼──────┐       │
│         ▼                                ▼      ▼       │
│  ┌─────────────┐ ┌─────────────┐ ┌─────────────────┐   │
│  │   Tab 0:    │ │   Tab 1-9:  │ │   Dynamic Tabs  │   │
│  │  Message    │ │   Message/  │ │   (Compose,     │   │
│  │   Index     │ │  Compose/   │ │   Attachments,  │   │
│  └─────────────┘ │  Attachments│ │   Sync)         │   │
│                  └─────────────┘ └─────────────────┘   │
└───────────────────────────┬─────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────┐
│                    MuInterface                          │
│  ┌─────────────┐ ┌─────────────┐ ┌─────────────────┐   │
│  │   find()    │ │   view()    │ │    move()       │   │
│  │   index()   │ │  contacts() │ │ queue_reindex() │   │
│  └─────────────┘ └─────────────┘ └─────────────────┘   │
└───────────────────────────┬─────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────┐
│                    mu command-line                      │
│ mu find | cfind | extract | index | add | remove | info │
└───────────────────────────┬─────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────┐
│                    Maildir                              │
│              ~/Maildir/{cur,new,tmp}                    │
└─────────────────────────────────────────────────────────┘
```

## Modules

### bor/config.py

Handles configuration loading from `~/.config/bor.conf` (TOML format).

Key classes:
- `Config` - Main configuration container
- `GeneralConfig`, `FoldersConfig`, `SmtpConfig`, etc. - Section-specific configs

Functions:
- `load_config()` - Load configuration from file
- `get_config()` - Get global config singleton

### bor/mu.py

Interface to the mu mail indexer.

Key classes:
- `EmailAddress` - Email address with name and email
- `EmailMessage` - Email message with all metadata
- `MuInterface` - Main interface to mu commands

Key methods:
- `find()` - Search messages
- `view()` - Get full message content by parsing the Maildir file directly with Python's `email` package (no `mu view`); also parses any `text/calendar` part into `EmailMessage.calendar_event`
- `move()` - Move message between folders (a file move plus a queued reindex; `mu move` is not used)
- `undo_move()` - Move the last moved message back
- `find_contacts()` - Search contacts
- `extract_attachment()` - Extract attachment to file
- `queue_reindex()` - Queue a `mu remove`/`mu add` database update for the background worker
- `wait_for_reindex()` - Block until queued reindexing has drained (worker threads only)

Every method here blocks: `find()` and `find_contacts()` spawn subprocesses,
`view()` parses the whole MIME message. **None of them may be called from the UI
thread** — callers use `asyncio.to_thread` or a Textual worker. Flag changes and
moves rename the file synchronously (cheap, and it is what actually changes
message state) and defer the mu database update to a background thread, batching
pending paths into a single `remove` and a single `add`. Anything that queries mu
afterwards calls `wait_for_reindex()` first, from its worker thread, so results
reflect pending changes.

`tests/test_ui_thread.py` drives the main flows (reply, forward, refresh,
thread view, address completion, send, attachments, sync) with a mock `mu` that
records which thread each call runs on, and fails if any of them runs on the UI
thread. SMTP delivery also runs on a worker thread, with a timeout.

### bor/ical.py

Parses `text/calendar` (iCalendar) invites via the `icalendar` library into a
display-friendly `CalendarEvent` dataclass. Embedded `VTIMEZONE` definitions are
honoured, so Windows/Exchange timezone names (e.g. "Eastern Standard Time")
resolve to the correct DST-aware offset. Parsing is defensive — malformed
invites yield `None` rather than raising.

Key items:
- `CalendarEvent` - Essential event fields (method, summary, start/end, location, organizer, status, recurrence)
- `parse_calendar()` - Parse an iCalendar payload into a `CalendarEvent`

The message viewer (`bor/tabs/message.py`) renders this as a formatted block
above the body via `format_calendar_event()`.

### bor/editing.py

Small text-editing helpers shared by the inputs: clipboard copy (via the optional
`pyperclip`), emacs-style kill-line for `Input` and `TextArea`, and newline
normalization.

### bor/llm/

The LLM assistant. Nothing here imports Textual widgets except lazily; mailbox
changes are limited to saving drafts.

- `tools.py` - `MailTools`: `search_mail`, `read_message`, `read_thread` and
  `show_results` over `MuInterface`; `create_draft` for unsent replies; and
  `read_file`, `write_file` and `append_messages` for user-named local files,
  in OpenAI function-calling format. `show_results` publishes a set of Message-IDs
  through a callback to the
  session; the index shows them with `K`. They run on worker threads,
  return text for the model plus a one-line summary for the transcript, never
  raise, and read with `view(mark_as_read=False)`. `MessageHandles` gives the
  model short names (`m1`, `m2`, ...) instead of Message-IDs. `strip_quoted()`
  drops quoted replies and Outlook-style history from bodies.
- `conversation.py` - `Conversation.ask()` streams a question, runs the tool
  calls one at a time, loops until the model answers, and yields events
  (`TextDelta`, `Thinking`, `ToolStarted`/`ToolFinished`, `TurnFinished` with
  token use and cost). It passes reasoning back on tool-call turns, enforces
  `max_tool_calls`, and rolls the history back if a question fails or is
  cancelled.
- `prompt.py` - The system prompt (identity, folders, mu query cheat sheet, the
  user's notes file) and the `<bor_context>` block sent with each question: the
  time, and from the index (`MessageIndexWidget.llm_view_state()`, read through
  `LLMSession.index_state`) the current view, the cursor message and the marked
  messages, each given a handle.
- `session.py` - `LLMSession` on `BorApp.llm`: API key lookup, the conversation,
  handles and transcript, so they outlive the LLM tab, and the result set
  (`results`, `results_title`), which also outlives the conversation. `make_client()` builds the
  `AsyncOpenAI` client (tests replace it).

### bor/app.py

Main Textual application.

Key classes:
- `BorApp` - Main application
- `BorTabbedContent` - The app's `TabbedContent` (a distinct type for querying)

Key methods:
- `add_tab()` - Add new tab
- `close_tab()` - Close tab
- `open_message()` - Open message in new tab
- `open_compose()` - Open compose in new tab
- `open_llm()` - Switch to the single LLM tab (creating it), optionally asking a question

### bor/tabs/

Tab widgets for different views.

#### base.py
- `BaseTab` - Base class for all tabs

#### message_index.py
- `MessageIndexWidget` - Message list with navigation and actions
- `SearchInput` - Search input with history (stored in `~/.local/share/bor/search_history`)
- LLM results view (`K`): `show_llm_results()` looks the session's Message-IDs up
  with one `msgid:` OR-query; `rerun_view()` (refresh, return to the tab,
  archive/delete) re-runs it, and `current_query` keeps the previous search for
  `Shift+K`
- `ConfirmBar`, `FlagBar`, `ReplyBar` - One-line prompts, also used by the message view
- `apply_flag()` - Applies a `FlagBar` choice to a message; shared with the message view

#### message.py
- `MessageViewWidget` - Single message display
- `MessageHeader` - Header display widget
- `UrlPickerBar` - URL chooser for `O`
- `format_calendar_event()` - Calendar invite summary block

#### compose.py
- `ComposeWidget` - Email composition
- `AddressInput` - Address input with autocompletion
- `ComposeTextArea` - Text area with shortcuts, and with targeted repainting
  (see below)

#### attachments.py
- `AttachmentsWidget` - Attachment list and preview
- `AttachmentItem` - List item for attachment
- `AttachmentPreview` - Preview pane

#### sync.py
- `SyncWidget` - External command runner with output

#### llm.py
- `LLMWidget` - Chat transcript (questions, tool lines, Markdown answers, usage)
  and the question line; runs one question at a time in a worker
- `QuestionInput` - Question line with in-session Up/Down history

## Data Flow

### Reading Email

```
User Input (search query)
    │
    ▼
MessageIndexWidget.search()
    │
    ▼
MuInterface.find(query)
    │
    ▼
subprocess: mu find --format=json
    │
    ▼
Parse JSON → List[EmailMessage]
    │
    ▼
Display in DataTable
```

### Viewing Email

```
User Input (Enter key)
    │
    ▼
BorApp.open_message(msg)
    │
    ▼
Create MessageViewWidget
    │
    ├──▶ Render headers from the index row immediately ("Loading..." body)
    │
    ▼
Worker thread: MuInterface.view(path)
    │
    ▼
Parse email file with email.parser, convert HTML to text,
build the body Text, rename the file to drop the unread flag
    │
    ▼
Back on the UI thread: display headers and body
```

The parse costs 100-200ms for a typical message, so it runs on a worker thread;
doing it inline froze the UI on every message open. An `exclusive` worker group
means holding `n` cancels superseded loads instead of queueing them.

### Sending Email

```
User Input (Ctrl+L L)
    │
    ▼
ComposeWidget._build_message()
    │
    ▼
Build MIME message
    │
    ▼
Connect to SMTP server
    │
    ▼
server.sendmail()
    │
    ▼
Save to Sent folder
    │
    ▼
Queue the new file with MuInterface.queue_reindex(added=...)
```

The background reindex worker runs `mu add` for the saved file. Folder searches,
including Archive, call `wait_for_reindex()` before `mu find`, so a newly sent
message is searchable without requiring a manual full `mu index` refresh.

## Tab Management

Tabs are managed using Textual's `TabbedContent` widget:

- **Tab 0**: Always Message Index (cannot be closed)
- **Tabs 1-9**: Dynamic tabs for messages, compose, etc.

Tab switching via Alt+0-9 uses priority key bindings, plus `BorApp.on_key`
detecting the characters some terminals (e.g. macOS Option+digit) produce
instead (`ALT_DIGIT_MAP`).

## Threading

Threaded searches pass mu's `--threads` option, which returns messages in thread
order. `MuInterface._compute_thread_levels()` then derives each message's depth
from its `References` chain (nearest visible ancestor + 1), and
`MessageIndexWidget._compute_thread_prefixes()` draws the `├ └ │` tree in the
subject column.

## Configuration Priority

1. `~/.config/bor.conf` (primary)
2. `~/.mailrc` (for email aliases)
3. System keyring (for passwords)
4. Built-in defaults

## Styling

Styles are defined inline in widget classes using Textual CSS (`DEFAULT_CSS`),
plus a little app-wide CSS in `BorApp.CSS`. Message list rows are not styled with
CSS classes: unread and flagged rows get Rich styles built from `[colors]`, and
marked rows show `display.flag_marked` in the flags column.

## UI responsiveness

Two rules keep the interface from stalling.

**Nothing blocking on the event loop.** Textual runs the UI on a single asyncio
loop, so any synchronous subprocess or heavy parse freezes the whole app —
including keyboard input. `mu` calls and MIME parsing therefore run via
`asyncio.to_thread` or a Textual worker. This is the single biggest source of
perceived lag; see the `bor/mu.py` and "Viewing Email" notes above.

**Keep full GC collections rare.** Rendering allocates heavily, so with default
thresholds a generation 2 collection ran every few seconds and blocked for
50-97ms. `BorApp._load_inbox` calls `_tune_gc()` once startup has settled: it
freezes the startup object graph out of future scans and raises the generation 1
and 2 thresholds, leaving generation 0 alone. `BOR_NO_GC_TUNING=1` disables it;
the test suite sets that globally via `tests/conftest.py`, since an app fixture
must not leave the interpreter's collector reconfigured for later tests.

**Repaint only what changed.** Textual has no cell-level diffing: a dirty region
is re-emitted wholesale as ANSI. A widget that repaints itself entirely on every
keystroke costs kilobytes per keypress, which is invisible locally but very
noticeable over SSH. `ComposeTextArea` exists partly for this reason — it
redeclares `TextArea.selection` with `repaint=False` and refreshes only the
affected lines, taking typing and cursor movement from ~11.3KB to ~385 bytes per
keystroke.

### Profiling

`bor/profiling.py` instruments the whole pipeline — frame composition time,
bytes written per frame, terminal drain time, every `mu` call tagged with
whether it ran on the UI thread, garbage collection, and event-loop stalls with
a sampled main-thread stack:

```bash
python -m bor.profiling            # run bor with instrumentation
python -m bor.profiling --report   # summarise the run
```

The log path defaults to `/tmp/borprof.jsonl` and can be set with `$BORPROF_LOG`.
When chasing a stall, check whether `mu` calls report `MAIN THREAD` and whether
the stall overlaps a gen2 collection before suspecting the render path.
