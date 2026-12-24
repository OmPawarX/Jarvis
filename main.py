import subprocess

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from desktop import open_application


app = FastAPI(title="NEXUS API")


class CommandRequest(BaseModel):
    command: str


@app.get("/")
def home():
    return {"message": "NEXUS is online"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post("/command")
def process_command(request: CommandRequest):

    command = request.command.strip()

    if command.casefold().startswith("open "):

        app_name = command[5:].strip()

        try:
            return open_application(app_name)

        except ValueError as error:
            raise HTTPException(400, detail=str(error))

        except subprocess.CalledProcessError:
            raise HTTPException(
                502,
                detail="Application launch failed"
            )

        except subprocess.TimeoutExpired:
            raise HTTPException(
                504,
                detail="Operation timed out"
            )

    raise HTTPException(
        status_code=400,
        detail="Unsupported command"
    )