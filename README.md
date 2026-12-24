# NEXUS 2.9 for macOS

## Start

Keep the existing Python environment and old NEXUS folder. Stop any earlier session with Control+C. Extract nexus-v2.9 onto your Desktop and run this in Terminal.

```sh
cd ~/Desktop/nexus-v2.9 && ~/Projects/nexus-ai/.venv/bin/python nexus.py
```

Check for **NEXUS 2.9.0**, stay quiet for microphone calibration, then wait for **Listening** before each turn. Say “stop listening” to exit. This build reuses your Python 3.12 environment, local Whisper model and Ollama with qwen3:4b. It includes source and offline tests. No new dependencies are required.

By default NEXUS performs clear, non-overwriting local creation commands immediately. It speaks progress during multi-step tasks and waits for playback to finish before listening again. Ambiguous requests, moves, online searches and external sends still have checks. Speech recognition can mishear you and cannot authenticate a speaker.

## App status and control

- “Is Calculator open or closed?” or “Which apps are running?” checks regular desktop apps without opening them.
- “Calculator” alone checks status. “Open it” acts on the recent app. “Switch to Pages” brings up Pages. NEXUS checks for a running copy before launching. A single minimized standard window can be restored with Accessibility access. Multiple windows may need your selection.
- “Calculate 20 percent of 500.” “What's displayed on Calculator?” Use basic mode with English labels, the sidebar closed and one Calculator window. Calculations reset the previous entry. The first command checks for 100.
- “Minimize Calculator” and “Restore Calculator” control a single window. “Close Calculator” requests a normal quit. Some apps may display a save prompt.

Opening an app and operating controls inside it are separate capabilities. In-app actions depend on the specific tools and controls available.

## Pages, file creation and listing

Try each line as a separate turn.

1. “Open Pages.”
2. “Now take a blank document and write an application in it that I can't come to college tomorrow.”
3. “Read it back.”
4. “Save the draft as Leave in Documents.”
5. “List files in Documents.”

The model drafts locally. If a simple leave request cannot be generated, NEXUS can use a disclosed local template. It writes to a new blank Pages document and checks the text. Readback and export use a copy of the verified draft held in memory for three minutes. Later manual edits in Pages are excluded. Export creates Leave.txt and leaves the Pages document unsaved. Review names and placeholders before sharing anything.

- “Create a folder called College on my Desktop.”
- “Create a file called Plan in College on my Desktop saying Submit by Friday.”
- “List files on my Desktop.” NEXUS prints the full visible list and speaks six entries at a time. Say “Next files” within two minutes. Hidden items and symbolic links are skipped. “List folders on Desktop” shows only folders.
- “Create a CSV file called Budget in Downloads.” Text, Markdown and CSV are supported. For a custom destination, say “Create a file called Ideas in a folder I choose” and use the Mac dialog.
- Commands with no destination use ~/NexusFiles. “Open my workspace” reveals that folder. “Save note Plan saying Study”, “Read note Plan” and “Move note Plan to College” use that workspace. Moves require an existing destination there and explicit confirmation.

## WhatsApp Desktop

Sign in to the WhatsApp desktop app on your Mac. Start with a harmless test document and a chat you can verify. Use the voice mode for attachment steps so WhatsApp remains in front.

1. Say “Send Leave dot txt from Documents to Rahul on WhatsApp” using the actual chat name. For multiple files, say “Send files to Rahul on WhatsApp” and select them in the Mac picker.
2. NEXUS checks the files and opens WhatsApp. It can fill a recognized empty search box. Open the correct conversation yourself, check the full filenames in Terminal, and click the empty message field.
3. Say “Attach files” to replace the Mac clipboard with the selected files. NEXUS attempts to paste only if it can identify the chat and empty composer. If it reports that it only copied the files, check the recipient, press Command+V, review the preview and click Send yourself. If a preview is already present, do not paste twice.
4. Only if NEXUS verifies a dedicated attachment preview and asks for the final phrase, say “Confirm send to Rahul” with the exact chat name. A generic yes cannot send. Say “Cancel” to disarm the request. Remove any existing preview yourself in WhatsApp. Requests expire after two minutes per step.

The accessibility layout varies between WhatsApp versions. Manual completion may be needed. A button press does not verify delivery. Check the chat before any retry. The clipboard keeps file references until replaced. Terminal logs may include filenames and spoken words. File checks reject empty files, ambiguous names and changed files. General WhatsApp messaging and bulk sending are outside this workflow.

## Options and troubleshooting

Append one of the following to the launch command.

- `--wake` requires Jarvis or Nexus before each voice turn, including confirmations.
- `--review` restores the earlier extra file creation prompts.
- `--practice` transcribes without acting. `--text` accepts typed commands. `--test-audio` tests existing playback.

“Chat mode” disables desktop actions. “Auto mode” enables commands and conversation. “Command mode” avoids chat fallback. “Clear session memory” clears recent conversation and draft context.

Grant only the permissions needed for the terminal host in System Settings → Privacy & Security. Microphone is for speech, Accessibility is for UI control, Automation may prompt for Pages and Files & Folders controls access to the chosen locations. See [Apple's guide](https://support.apple.com/guide/mac-help/mchld5a35146/mac).

Run `~/Projects/nexus-ai/.venv/bin/python test_nexus.py` from this folder for the offline suite. Tests use temporary files and simulated Mac APIs, audio, model responses and WhatsApp. The optional check.py adds read-only checks on macOS. Your actual voice, permissions and installed apps require live verification. The optional FastAPI server is unnecessary for voice operation. Leave it off.
