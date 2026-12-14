"""Vercel serverless entry point for the Flask application."""
from app import app

# Vercel's Python runtime discovers the WSGI application named `app`.
