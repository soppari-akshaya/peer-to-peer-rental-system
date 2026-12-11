import os

# Render sets PORT dynamically; bind 0.0.0.0:$PORT for public traffic
bind = f"0.0.0.0:{os.getenv('PORT', '10000')}"

# Flask-SocketIO threading + simple-websocket requires a single worker with gthread threads
worker_class = "gthread"
workers = 1
threads = 100
timeout = 120
