# PyGDO Debugging Capabilities

Debugging. One of the funniest tasks during development, always there for a surprise.

In this chapter we will take a look at the excellent debugging and profiling tools that come with PyGDO.

## Database Debugging

Put the `protected.toml` `debug.db` to *1* for global query log,
or *2* for additional stacktraces for each query.

You can call `.debug()` on a single query to debug only a single query.

```
GDO_User.select().debug()
```

`GDODBException` shows the full query on an error, for easy and rapid development.

## Dog connector flow

In Dog's live log, filter for `DOG_FLOW`. Each line identifies the connector,
server, layer, direction, event, and status. For example:

```text
… DOG_FLOW connector=irc server=libera layer=message dir=in event=message scope=channel status=received
… DOG_FLOW connector=irc server=libera layer=message dir=out event=message scope=channel status=handoff
```

`message` tracks dispatch and common sends. `handoff` means the connector's send
call returned, not that anyone received the message. `wire` tracks IRC protocol
traffic separately; don't count a handoff and a wire write as two sends.
`adapter` covers selected paths outside ordinary messages, such as a TCP
handshake or SIP transcript event. The log does not include message bodies,
recipients, transcripts, or credentials. IRC can include allowlisted protocol
metadata, such as parameter counts, with other protocol arguments redacted.
