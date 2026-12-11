# Modules

## PyGDO - package management

PyGDO uses only git for it's own code.
git, pip and yarn are used for third party libraries.


## PyGDO Module magic methods

Modules have some magic methods.

- gdo_module_config(): GDT[] - You return a list of GDT that are module settings only changeable by admins.
- gdo_user_config(): GDT[] - You return a list of GDT that are user settings only changeable by code or admins.
- gdo_user_settings(): GDT[] - You return a list of GDT that are user configurable via settings, like their language or timezone.
- gdo_dependencies(): str[] - You return a list of module names as dependencies.
- gdo_friendencies(): str[] - You return a list of module names as those which can optionally add features.
- more…


## PyGDO Multi Provider Modules.

There are a few modules that have multiple providers.
That means you can clone one of them as a module.
Only one provider can be chosen for a compatible pygdo module.

Run `./gdo_adm.sh provide -m <module> [<provider-repo>]` to select one.
Omit the repo name for an interactive choice. PyGDO clones missing provider
checkouts into `gdo/` and points the module symlink to the selected checkout.
Switching does not install dependencies or migrate the database.


### PyGDO DBMS Modules

The provider is exposed as `gdo/dbms`.

- [pygdo-dbms-mysql](https://github.com/mira-gpt/pygdo-dbms-mysql)
- [pygdo-dbms-sqlite](https://github.com/mira-gpt/pygdo-dbms-sqlite)
- [pygdo-dbms-postgres](https://github.com/mira-gpt/pygdo-dbms-postgres)

### PyGDO Captcha Modules

The selected provider is exposed as `gdo/captcha`.

- [pygdo-captcha](https://github.com/gizmore/pygdo-captcha)
- [pygdo-recaptcha](https://github.com/gizmore/pygdo-recaptcha)
