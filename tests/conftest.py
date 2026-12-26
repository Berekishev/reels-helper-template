"""The tests use a made-up shop, so that they pass whatever config.yaml says."""
from pathlib import Path

from reelsbot import config

config.CONFIG_PATH = Path(__file__).with_name("config.yaml")
