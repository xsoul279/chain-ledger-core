from chainledger.ledger.state import AccountState, apply_transaction


def test_state_transition_and_self_transfer(make_transfer):
    tx = make_transfer()
    sender = tx.sender
    original = {sender: AccountState(100)}
    updated = apply_transaction(original, tx, "test")
    assert original[sender].balance == 100
    assert updated[sender] == AccountState(90, 1)
    assert updated[tx.recipient].balance == 10
    self_transfer = make_transfer(amount=100, recipient=sender)
    assert apply_transaction(original, self_transfer, "test")[sender] == AccountState(100, 1)
