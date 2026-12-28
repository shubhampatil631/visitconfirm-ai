from typing import Literal, Optional

from pydantic import BaseModel, Field

Slot = Literal["10-12", "12-14", "14-16", "16-18"]
Intent = Literal["confirm", "cancel", "reschedule", "unclear", "opt_out", "question"]


class CustomerReply(BaseModel):
    intent: Intent = Field(description="Customer intent inferred from the reply.")
    problem: Optional[str] = Field(
        default=None, description="Short description of the appliance problem."
    )
    landmark: Optional[str] = Field(
        default=None, description="Address landmark if mentioned."
    )
    slot: Optional[Slot] = Field(
        default=None, description="Preferred time slot if mentioned."
    )
    slot_certainty: Literal["confirmed", "tentative", "none"] = Field(
        default="none",
        description="Whether the customer committed to a specific slot.",
    )
    urgent: bool = Field(
        default=False,
        description="True for safety hazards like burning smell, smoke, or sparks.",
    )
    opt_out: bool = Field(
        default=False,
        description="True if the customer asks not to be called again (DND).",
    )
    question: Optional[str] = Field(
        default=None, description="Customer question to answer via FAQ/price list."
    )
    language: Literal["en", "hi", "mixed"] = Field(
        default="en", description="Language of the customer reply."
    )


class RagAnswer(BaseModel):
    answerable: bool = Field(
        description="True only if the provided chunks directly answer the question."
    )
    answer: str = Field(
        description="Short answer grounded only in the provided chunks, or empty if not answerable."
    )
