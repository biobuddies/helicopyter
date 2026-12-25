"""Demonstrate a public JAM stack."""

from helicopyter import provide
from helicopyter.cloudflare import jam

provide('cloudflare/cloudflare', '5.25.0')
jam('demojampublic.example.com/')
