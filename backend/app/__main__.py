import uvicorn

from .config import HOST, PORT
from .logs import configure

configure()
uvicorn.run("app.main:app", host=HOST, port=PORT, access_log=False)  # app.logs writes the access line, without the query
