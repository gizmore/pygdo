# PyGDO Database

We currently only use and feature mariadb/mysql.
PyGDO does not use fancy stuff. (JSON is the only thing maybe, but no fancy lookups used atm)
It should be easy to add a few `pygdo-dbms-*` modules.

### Notable PyGDO Database Details

- PyGDO does not automagically convert the data from the mysql connection to python objects as Datetime.
This is to speed up things. A lot. For every DB stuff. Always.

- PyGDO does not require you to write a single migration. Simply use `./gdo_admin migrate -a` and you are fine.
Of course that is maybe not an option on a live system, but we made good experiences so far.

- PyGDO does make heavy and easy use of cascading in InnoDB. (Mira: we kinda could auto-delete cascades in software, when the database does not feature cascading?) now answer mira :)