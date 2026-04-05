import sys
import logging
import os

# Lisa Flask projekti kataloog PATH-i
sys.path.insert(0, "/var/www/creatorsofcode.com/smart-id")

# Kasuta virtuaalset keskkonda
activate_this = "/var/www/creatorsofcode.com/smart-id/venv/bin/activate_this.py"
with open(activate_this) as file_:
    exec(file_.read(), dict(__file__=activate_this))

from app import app as application  # <- sinu Flask instants

# Logimine
logging.basicConfig(stream=sys.stdout, level=logging.DEBUG)