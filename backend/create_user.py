"""Create or update a login account directly (bypassing signup approval).
Useful for seeding auditors/admins. For grantee users, prefer the portal
signup + super-admin approval flow.

Usage:
    python create_user.py <username> <password> [role] ["Display Name"] [email]

    role is one of: user | auditor | super_admin   (default: auditor)

Running it again for an existing username resets that person's password/role.
"""
import sys

from app.database import Base, SessionLocal, engine
from app.models import User, ALL_ROLES, ROLE_AUDITOR
from app.auth import hash_password

Base.metadata.create_all(engine)   # safe to call anytime -- only creates missing tables


def main():
    if len(sys.argv) < 3:
        print('usage: python create_user.py <username> <password> [role] ["Display Name"] [email]')
        print(f'       role in {ALL_ROLES} (default: {ROLE_AUDITOR})')
        sys.exit(1)
    username, password = sys.argv[1], sys.argv[2]
    role = sys.argv[3] if len(sys.argv) > 3 else ROLE_AUDITOR
    display = sys.argv[4] if len(sys.argv) > 4 else username
    email = sys.argv[5] if len(sys.argv) > 5 else f"{username}@agency.local"
    if role not in ALL_ROLES:
        print(f"role must be one of {ALL_ROLES}")
        sys.exit(1)

    db = SessionLocal()
    user = db.query(User).filter_by(username=username).first()
    if user:
        user.hashed_password = hash_password(password)
        user.display_name = display
        user.role = role
        print(f"updated user '{username}' ({role})")
    else:
        db.add(User(username=username, hashed_password=hash_password(password),
                    display_name=display, role=role, email=email, is_active=True))
        print(f"created user '{username}' ({display}, {role})")
    db.commit()
    db.close()


if __name__ == "__main__":
    main()
