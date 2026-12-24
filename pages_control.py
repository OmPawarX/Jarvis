import subprocess


def create_pages_document(text: str):

    if not text.strip():
        raise ValueError("Document content cannot be empty")

    script = '''
    on run argv
        set contentText to item 1 of argv

        tell application "Pages"
            activate

            set newDoc to make new document with properties ¬
                {document template:template "Blank"}

            tell newDoc
                set body text to contentText
                return body text as text
            end tell

        end tell
    end run
    '''

    try:

        result = subprocess.run(
            ["/usr/bin/osascript", "-e", script, text],
            capture_output=True,
            text=True,
            check=True,
            timeout=30
        )

    except subprocess.CalledProcessError as error:
        raise RuntimeError(error.stderr.strip()) from None

    actual_text = result.stdout.replace("\r", "\n").strip()

    return {
        "status": "completed" if actual_text == text.strip()
                  else "verification_required",
        "application": "Pages",
        "verified": actual_text == text.strip()
    }