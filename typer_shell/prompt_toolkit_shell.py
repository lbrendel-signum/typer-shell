"""
Prompt Toolkit integration for typer-shell

This module provides a prompt_toolkit-based shell that offers enhanced features:
- Auto-completion for commands, options, and subcommands
- Syntax highlighting
- Better history management
- Visual feedback during typing
"""

import os
import shlex
import traceback
from typing import Callable, Optional

import click
from prompt_toolkit import PromptSession
from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.history import FileHistory
from rich import print

# Default history file path
DEFAULT_HISTORY_FILE = os.path.join(os.path.expanduser("~"), ".typer-shell-history")


class ClickCompleter(Completer):
    """Completer for click commands that works with prompt_toolkit"""

    def __init__(self, ctx: click.Context):
        self.ctx = ctx

    def get_completions(self, document, complete_event):
        """Generate completions based on the current input"""
        text = document.text_before_cursor
        words = shlex.split(text) if text else []

        # Get the command being typed
        if not words:
            # Show all available commands
            if isinstance(self.ctx.command, click.MultiCommand):
                for name in self.ctx.command.list_commands(self.ctx):
                    cmd = self.ctx.command.get_command(self.ctx, name)
                    if cmd and not cmd.hidden:
                        yield Completion(
                            name,
                            start_position=0,
                            display_meta=self._get_command_help(cmd),
                        )
        else:
            command_name = words[0]

            # Check if we're completing the command name itself
            if len(words) == 1 and not text.endswith(" "):
                # Complete command names
                if isinstance(self.ctx.command, click.MultiCommand):
                    for name in self.ctx.command.list_commands(self.ctx):
                        if name.startswith(command_name):
                            cmd = self.ctx.command.get_command(self.ctx, name)
                            if cmd and not cmd.hidden:
                                yield Completion(
                                    name,
                                    start_position=-len(command_name),
                                    display_meta=self._get_command_help(cmd),
                                )
            else:
                # Complete options and arguments for the command
                if isinstance(self.ctx.command, click.MultiCommand):
                    command = self.ctx.command.get_command(self.ctx, command_name)
                    if command:
                        # Get the current word being completed
                        current_word = words[-1] if not text.endswith(" ") else ""

                        # If it's a subcommand group, show subcommands
                        if isinstance(command, click.MultiCommand):
                            for subname in command.list_commands(self.ctx):
                                if subname.startswith(current_word):
                                    subcmd = command.get_command(self.ctx, subname)
                                    if subcmd and not subcmd.hidden:
                                        yield Completion(
                                            subname,
                                            start_position=-len(current_word),
                                            display_meta=self._get_command_help(subcmd),
                                        )

                        # Complete options
                        for param in command.params:
                            if isinstance(param, click.Option):
                                for opt in param.opts:
                                    if opt.startswith(current_word):
                                        yield Completion(
                                            opt,
                                            start_position=-len(current_word),
                                            display_meta=param.help or "",
                                        )

    def _get_command_help(self, command: click.Command) -> str:
        """Get the help text for a command"""
        if command.help:
            # Return the first line of help
            return command.help.split("\n")[0]
        return ""


class PromptToolkitShell:
    """A shell implementation using prompt_toolkit for enhanced UX"""

    def __init__(
        self,
        ctx: click.Context,
        prompt: str = ">> ",
        intro: Optional[str] = None,
        hist_file: Optional[str] = None,
        on_finished: Optional[Callable] = None,
    ):
        self.ctx = ctx
        self.prompt_text = prompt
        self.intro = intro
        self.on_finished = on_finished

        # Set up history file
        if hist_file is None:
            hist_file = DEFAULT_HISTORY_FILE
        self.hist_file = os.path.abspath(hist_file)

        # Make the parent directory if it doesn't exist
        hist_dir = os.path.dirname(self.hist_file)
        if not os.path.isdir(hist_dir):
            os.makedirs(hist_dir)

        # Create prompt session with history and auto-suggest
        self.session = PromptSession(
            history=FileHistory(self.hist_file),
            auto_suggest=AutoSuggestFromHistory(),
            completer=ClickCompleter(ctx),
            complete_while_typing=True,
        )

        self.default = None

    def cmdloop(self):
        """Main command loop"""
        if self.intro:
            print(self.intro)

        try:
            while True:
                try:
                    # Get input from user with prompt_toolkit
                    line = self.session.prompt(self.prompt_text)

                    # Skip empty lines
                    if not line.strip():
                        continue

                    # Process the command
                    stop = self.onecmd(line)
                    if stop:
                        break

                except KeyboardInterrupt:
                    print("\nKeyboardInterrupt")
                    continue
                except EOFError:
                    print()
                    break
        finally:
            if self.on_finished:
                self.on_finished(self.ctx)

    def onecmd(self, line: str) -> bool:
        """Process a single command"""
        # Parse the command
        parts = shlex.split(line)
        if not parts:
            return False

        command_name = parts[0]

        # Handle built-in commands
        if command_name in ("exit", "quit"):
            return True

        # Get the command from the context
        if isinstance(self.ctx.command, click.MultiCommand):
            command = self.ctx.command.get_command(self.ctx, command_name)
        else:
            command = None

        if command:
            # Execute the command
            try:
                command.main(
                    args=parts[1:],
                    prog_name=command_name,
                    standalone_mode=False,
                    parent=self.ctx,
                )
            except click.ClickException as e:
                e.show()
            except click.Abort:
                pass
            except SystemExit:
                # Catch sys.exit() from help commands
                pass
            except Exception as e:
                traceback.print_exception(type(e), e, e.__traceback__)
        else:
            # Try default command if it exists
            if self.default:
                try:
                    self.default(line)
                except Exception as e:
                    traceback.print_exception(type(e), e, e.__traceback__)
            else:
                print(f"[red]Command not found: {command_name}[/red]")

        return False


def make_prompt_toolkit_shell(
    ctx: click.Context,
    prompt: str = ">> ",
    intro: Optional[str] = None,
    hist_file: Optional[str] = None,
    on_finished: Optional[Callable] = None,
) -> PromptToolkitShell:
    """
    Create a prompt_toolkit-based shell for a click context

    Args:
        ctx: Click context containing the command group
        prompt: The prompt string to display
        intro: Introduction message to show at startup
        hist_file: Path to history file (default: ~/.typer-shell-history)
        on_finished: Callback to run when shell exits

    Returns:
        PromptToolkitShell instance
    """
    assert isinstance(ctx, click.Context)
    assert isinstance(ctx.command, click.MultiCommand)

    # Set this to None so it doesn't get printed in usage messages
    ctx.info_name = None

    # Create and return the shell
    return PromptToolkitShell(
        ctx=ctx,
        prompt=prompt,
        intro=intro,
        hist_file=hist_file,
        on_finished=on_finished,
    )
