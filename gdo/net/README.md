# PyGDO Net

The TCP connector also accepts local Unix stream connections on Linux.
By default the socket is `temp/dog/dog.sock` below the PyGDO checkout;
set Net's `unix_socket` setting to change the path or clear it to disable
the local listener. The socket directory must be owned by Dog's Unix user
with mode 0700. The socket is mode 0600 and accepts only that same Unix UID.

Connect as Dog's Unix user, for example with `nc -U temp/dog/dog.sock`.
The greeting, `$tcpauth`, commands, accounts and replies are the same as
on the TCP socket. Local access is not a login. The Unix connection does
not send these bytes over the IP network, but it is not encryption.
Existing TCP clients and settings are unchanged. Give independently
configured Dogs separate Unix socket paths.
