"""Endpoints FastAPI minces au-dessus des fonctions pures (REQ-013)."""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from payroll_service.calc import payslip

app = FastAPI(title="payroll-service")


class PayslipRequest(BaseModel):
    hours: float
    rate: float
    seniority_years: int = 0


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/payslip")
def post_payslip(req: PayslipRequest) -> dict:
    try:
        return payslip(req.hours, req.rate, req.seniority_years)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
