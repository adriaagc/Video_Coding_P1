from fastapi import FastAPI

app = FastAPI(title="Practice 1 API")

@app.get("/health")
def health_check():
    return {"status": "ok"}