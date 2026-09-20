from fastapi import FastAPI
app=FastAPI(title="Project-CRM")

@app.get("/")
async def root():
    return {"message": "Project CRM API is running!"}

@app.get("/health")
async def health_check():
    return {"status": "healthy"}

