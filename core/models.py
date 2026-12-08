from django.db import models


class User(models.Model):

    user_id = models.BigAutoField(primary_key=True)

    name = models.CharField(max_length=150)

    username = models.CharField(max_length=100, unique=True)

    email = models.EmailField(max_length=254, unique=True)

    password_hash = models.CharField(max_length=255)

    is_admin = models.BooleanField(default=False)

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'users'

    def __str__(self):
        return self.username