###########################################################
# File: mongo.py
#
# Description: MongoDB client + database getters
###########################################################

from __future__ import annotations

from functools import lru_cache

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.server_api import ServerApi
from src.config import settings


load_dotenv()


@lru_cache(maxsize=1)
def get_client() -> MongoClient | None:
    uri = settings.mongo_uri()
    if not uri:
        return None
    return MongoClient(uri, server_api=ServerApi("1"))


def get_db():
    client = get_client()
    if client is None:
        raise RuntimeError("MONGO_URI is not set")
    return client[settings.database_name()]


def get_db_optional():
    client = get_client()
    if client is None:
        return None
    return client[settings.database_name()]

