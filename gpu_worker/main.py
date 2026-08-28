"""GPU Worker main module - B3 compatibility re-exports"""
import sys

# When imported, alias this module to worker.runner so patches to main.* affect runtime
if __name__ != "__main__":
    from worker import runner
    sys.modules[__name__] = runner
else:
    # Direct execution: run main from worker.runner
    import asyncio
    from worker.runner import main
    asyncio.run(main())
