from django.db import models


class Customer(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=200)
    tax_code = models.CharField(max_length=20)
    phone = models.CharField(max_length=20)
    email = models.EmailField(max_length=254)
    address = models.CharField(max_length=255)
    province = models.CharField(max_length=100)
    payment_terms_days = models.IntegerField()
    is_active = models.BooleanField()

    class Meta:
        db_table = "customers"

    def __str__(self):
        return self.code


class Location(models.Model):
    class Type(models.TextChoices):
        WAREHOUSE = "warehouse", "Kho"
        PORT = "port", "Cảng"
        DEPOT = "depot", "Bãi xe"
        CUSTOMER_SITE = "customer_site", "Điểm khách hàng"

    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=150)
    address = models.CharField(max_length=255)
    province = models.CharField(max_length=100)
    lat = models.FloatField()
    lng = models.FloatField()
    location_type = models.CharField(max_length=20, choices=Type.choices)

    class Meta:
        db_table = "locations"

    def __str__(self):
        return self.code
