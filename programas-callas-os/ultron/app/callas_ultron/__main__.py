import sys

if '--preparar' in sys.argv:
    from .motor import prepare
    prepare()
else:
    from .janela import main
    sys.exit(main())
