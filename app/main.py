from fastapi import FastAPI

app = FastAPI(title="Twiggy Genie")


@app.get("/healthz")
def healthz() -> dict[str, str]:
    # Never touch the database here: the uptime monitor calls this every 10 minutes,
    # and waking Neon each time would use up its free compute hours.
    return {"status": "ok"}
