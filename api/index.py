"""Vercel serverless entry point.

Vercel's Python runtime looks for an ``app`` WSGI callable in this module.
Every HTTP request is routed here by vercel.json and handled by Flask.
"""
from app import create_app

app = create_app()
