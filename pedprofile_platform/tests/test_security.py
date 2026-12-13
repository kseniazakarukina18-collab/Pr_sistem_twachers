from app.security import hash_password, verify_password

def test_password_hash_roundtrip():
    encoded = hash_password("sample-password")
    assert encoded != "sample-password"
    assert verify_password("sample-password", encoded)
    assert not verify_password("wrong-password", encoded)
