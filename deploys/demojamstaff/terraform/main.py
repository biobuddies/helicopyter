"""Demonstrate a staff-only JAM stack."""

from helicopyter import provide
from helicopyter.cloudflare import jam

provide('cloudflare/cloudflare', '5.30.0')
jam('staff@admin.example.net/', api=True)
