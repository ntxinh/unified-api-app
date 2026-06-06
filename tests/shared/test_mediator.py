from dataclasses import dataclass

from app.shared import mediator


@dataclass
class FakeCommand:
    value: int


async def test_send_dispatches_to_registered_handler():
    @mediator.handles(FakeCommand)
    async def handle(cmd: FakeCommand, deps) -> int:
        return cmd.value * 2

    result = await mediator.send(FakeCommand(value=21), deps=None)
    assert result == 42
