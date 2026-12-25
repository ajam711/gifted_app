import base64

from django.contrib.auth.models import User
from django.utils import timezone

from gifts.models import Connection, Person

PASSWORD = "test-pass-ada-bea"

# A red 8 by 6 JPEG, and the same as a form sends it.
JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDABsSFBcUERsXFhceHBsgKEIrKCUlKFE6PTBCYFVlZF9V"
    "XVtqeJmBanGQc1tdhbWGkJ6jq62rZ4C8ybqmx5moq6T/2wBDARweHigjKE4rK06kbl1upKSkpKSk"
    "pKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKT/wAARCAAGAAgDASIA"
    "AhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAT/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFQEB"
    "AQAAAAAAAAAAAAAAAAAABAX/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIRAxEAPwCMAdXf"
    "/9k="
)
JPEG_FORM_VALUE = "data:image/jpeg;base64," + base64.b64encode(JPEG).decode()


def jpeg_sized(width: int, height: int) -> bytes:
    """``JPEG`` with another size written in its header."""

    size = b"\x08" + (6).to_bytes(2) + (8).to_bytes(2)
    return JPEG.replace(size, b"\x08" + height.to_bytes(2) + width.to_bytes(2), 1)


def two_people() -> tuple[Person, Person]:
    """Ada and Bea, each with a User, already connected."""

    ada_user = User.objects.create_user("ada", "ada@example.com", PASSWORD)
    bea_user = User.objects.create_user("bea", "bea@example.com", PASSWORD)
    ada = Person.objects.create(user=ada_user, name="Ada", email="ada@example.com")
    bea = Person.objects.create(user=bea_user, name="Bea", email="bea@example.com")
    first, second = (ada, bea) if ada.id < bea.id else (bea, ada)
    Connection.objects.create(
        person_a=first, person_b=second, created_at=timezone.now()
    )
    return ada, bea
