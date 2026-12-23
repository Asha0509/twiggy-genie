from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings

# pre_ping: Neon suspends idle compute and drops connections, so test each one before use.
engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(engine)
