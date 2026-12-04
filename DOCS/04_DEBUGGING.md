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

Dog writes connector flow to `YYYY-MM-DD_dog-flow.log` in the configured log
directory, not to the REPL. The arrow points to the recipient:

```text
libera << user
user << libera
libera << wire PING
wire << libera PONG
```

Ordinary output lines indicate local handoff, not remote delivery. `wire` tracks
IRC protocol traffic separately; don't count a handoff and a wire write as two
sends. Selected bypasses and failures include an event or status. The log does
not include message bodies, recipients, transcripts, credentials, or IRC arguments.
Dog queues lines and writes batches off the event loop, normally every 100 ms.
The queue is bounded; a later successful batch reports any dropped lines.
