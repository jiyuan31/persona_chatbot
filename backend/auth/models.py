from dataclasses import dataclass


@dataclass(frozen=True)
class CurrentPrincipal:
    user_id: str
    session_id: str
    account_type: str

    @property
    def is_guest(self) -> bool:
        return self.account_type == "guest"

    @property
    def is_account(self) -> bool:
        return self.account_type == "account"
