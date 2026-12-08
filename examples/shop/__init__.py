"""
A small application wired with distage. It takes orders, charges for them and stores them, and it
can be assembled in several ways::

    repo   prod | dummy        orders in files, or in memory
    world  real | mock         payments over HTTP, or recorded in memory
    scene  managed | provided  the data directory is created and removed by the application,
                               or given to it

`shop.py` holds the application; its classes and functions know nothing about dependency
injection. `module.py` says how they fit together under each choice.
"""
