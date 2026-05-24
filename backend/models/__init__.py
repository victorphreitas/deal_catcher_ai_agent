# Import every model module here so all ORM classes are registered with Base
# before Base.metadata.create_all() is called in the lifespan.
from backend.models import north_data  # noqa: F401
