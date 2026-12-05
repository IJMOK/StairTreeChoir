"""Viewer messages: people send a message (WhatsApp now, a QR web form later) and the trees say it.

The phone (Pixel 8a, Tasker) speaks the text to a WAV with a Google voice and POSTs both here.
This service filters, queues and (later phases) lip-syncs and hands the message to FPP.
It runs as a Home Assistant add-on on the Pi 5 (ha-addon/stair_tree_messages/).
See docs/viewer-messages.md.
"""
