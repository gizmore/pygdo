# PyGDO Database


### Notable PyGDO Database Details

- PyGDO does not automagically convert the data from the mysql connection to python objects as Datetime.
This is to speed up things. A lot. For every DB stuff. Always.

- PyGDO does not require you to write a single migration. Simply use `./gdo_admin migrate -a` and you are fine.
Of course that is maybe not an option on a live system, but we made good experiences so far.

- PyGDO tries to avoid database activity. A simple landing page shall - despite session and user loading and online list management - use not even a db connection at all.
