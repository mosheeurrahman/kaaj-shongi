from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


DocumentKind = Literal["identity", "certificate", "trade_license"]
ApplicationStatus = Literal["pending", "approved", "rejected", "revoked"]


class VerificationDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: Literal["approve", "reject", "revoke"]
    reason: str | None = Field(default=None, max_length=1000, pattern=r"^[^\x00]*$")

    @model_validator(mode="after")
    def require_reason(self):
        if self.decision != "approve" and not self.reason:
            raise ValueError("Explain why the application was rejected or verification was revoked.")
        return self
