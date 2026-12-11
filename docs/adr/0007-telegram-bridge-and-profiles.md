# ADR 0007 — Own Telegram bridge with profiles per chat

- **Status:** accepted
- **Date:** 2026-12-09

## Context

Vör must be able to work with several people and chats: the owner, a partner and a family group, later also
other channels. Private knowledge must not end up in the wrong chat.

The Claude Code Channels plugin for Telegram gives all allowed chats to **one** session with **one** brain.
Which scopes Vör may use would then only be in the work rules. That cannot be enforced: the model
decides itself what it talks about, the memory server does not know which chat sent a message, and a
prompt injection or a mistake is enough for a leak. Channels is also a research preview.

## Decision

We build an own, thin bridge (`vor-bridge`, Python) and drop the plugin.

- **One bot, one token.** The bridge reads the messages (outgoing polling, no open port) and determines a
  **profile** per chat ID.
- **Profile** (in `vor.yaml`): name, language, tone, allowed scopes and whether Vör may write. By default one
  profile, `me`, with all scopes.
- **Link** chat → profile is not in `vor.yaml` but in a file of its own on the LXC (permissions 600): it is
  personal data, and it is filled automatically. A link is `channel:id` (for example
  `telegram:123`), so other channels can later point to the same profiles.
- **Linking** goes with a link window of ten minutes that only the owner opens (own chat or CLI,
  `vor profile link <profile>`). The first new chat that writes is put to the owner; only after
  their approval is the link done. Unknown chats get no answer at all. The approval goes through code,
  never through the model.
- **One session per message** (`claude -p`, with `--resume` for the thread per chat), in a workdir of its own per
  profile. The memory server for that session only gets the allowed scopes (`VOR_SCOPES`) and refuses the
  rest in all tools: a real lock, not an agreement.
- **The bridge sends the answer** back to the chat the message came from. The model does not choose the
  destination.
- Notifications from Vör itself (`vor-notification`) only go to chats of the profile `me`, unless a task
  says otherwise.

## Consequences

- Real separation per profile, and an extra person or group is a link, not a new installation.
- No dependency on a research preview; channels such as Slack or Signal become extra connections to the
  same profiles.
- More build work, and we have to rebuild what the plugin did: typing indicator, reaction on receipt, photos.
- Every message costs a few seconds of startup time; no sessions holding memory on the LXC.
- The write lock in `vor-mcp` must work between processes (check and test).
- What a family profile writes lands in the scope `family` and is visible to the owner; that must be known and
  agreed by those involved.
- Until the bridge is ready the plugin keeps running for the owner's chat; both at the same time is not possible (one
  token, one reader).
