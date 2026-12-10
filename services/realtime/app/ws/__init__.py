"""Connection layer shared by every Realtime WebSocket route (campus now, golden bell in F-GB).

It knows nothing about a route's meaning: admission (draining, Origin, per-IP cap), one
bounded send queue per connection, inbound size/JSON/type checks, rate limiting, idle
timeout, close codes, and draining on shutdown.
"""
