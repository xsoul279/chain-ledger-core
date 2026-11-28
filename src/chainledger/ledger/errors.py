class LedgerError(ValueError):
    pass


class InvalidTransaction(LedgerError):
    pass


class InvalidChain(LedgerError):
    pass


class Conflict(LedgerError):
    pass


class MissingParent(Conflict):
    pass
