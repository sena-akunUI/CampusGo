from django.db import models

# Create your models here.

from django.contrib.auth.models import AbstractUser

FACULTY_CHOICES = [
    (f, f) for f in [
        "FK", "FKG", "FKM", "FIK", "FF", "FT", "FMIPA", "Fasilkom",
        "FH", "Fisip", "FPsi", "FEB", "FIB", "FIA", "Vokasi",
    ]
]

class User(AbstractUser):
    email = models.EmailField(unique=True)

    faculty = models.CharField(
        max_length=100,
        blank=True,
        choices=FACULTY_CHOICES
    )

    phone_number = models.CharField(
        max_length=20,
        blank=True
    )

    saldo = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.username