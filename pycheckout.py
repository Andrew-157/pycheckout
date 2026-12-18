import shlex
import subprocess
import sys
from pathlib import Path
from typing import Annotated, cast

import pyperclip
from prompt_toolkit.formatted_text import HTML
from prompt_toolkit.shortcuts import choice
from prompt_toolkit.styles import Style
from pygit2 import Branch, Commit, Repository, discover_repository
from pygit2.enums import BranchType
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn


class PyCheckoutError(Exception):
    """Exception to be raised by PyCheckout class."""


class PyCheckout:
    def __init__(
        self,
        repo_path: str | Path | None = None,
        use_tui: bool = True
    ):
        self.repository = repo_path
        self.use_tui = use_tui

    @property
    def repository(self) -> str | None:
        if self._repository:
            return str(Path(self._repository.path).parent.absolute())
        return None

    @repository.setter
    def repository(self, repo_path: str | Path | None):
        if not repo_path:
            self._repository = None
        else:
            repo = discover_repository(repo_path)
            if not repo:
                raise PyCheckoutError(f'Git repository not found at "{repo_path}"')
            try:
                self._repository = Repository(repo)
            except Exception as exc:
                raise PyCheckoutError(f'Failed to initialize repository under path "{repo_path}"') from exc

    @property
    def local_branches(self) -> list[str]:
        if not self._repository:
            raise PyCheckoutError('Cannot list local branches without initialized repository')
        return list(self._repository.branches.local)

    @property
    def checked_out_branch(self) -> str:
        if not self._repository:
            raise PyCheckoutError('Cannot get currently checked out branch without initialized repository')
        return self._repository.head.shorthand

    def _get_branch_name_from_tui(self) -> str:
        if not self.use_tui:
            raise PyCheckoutError('Cannot get branch from user with TUI mode disabled')
        if not self._repository:
            raise PyCheckoutError('Cannot use TUI mode without initialized repository')
        try:
            style = Style.from_dict({
                'current-branch': 'fg:#2ecc71 bold'
            })
            branch_name = choice(
                message="Choose a branch:",
                options = [
                    (br, HTML(f'<current-branch>* {br}</current-branch>'))
                    if br == self.checked_out_branch
                    else (br, br)
                    for br in self.local_branches
                ],
                style=style,
            )
            return branch_name
        except KeyboardInterrupt:
            sys.exit(0)

    def _copy_to_clipboard(
        self,
        to_copy: str,
    ) -> None:
        pyperclip.copy(to_copy)

    def fetch(self):
        # Apparently it is too painful to handle authentication with pygit2, so we will just call `git fetch`
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            transient=True,
            disable=not self.use_tui,
        ) as progress:
            progress.add_task(description="Fetching remote branches", total=None)
            proc = subprocess.run(
                shlex.split(
                    "git fetch origin"
                ),
                cwd=self.repository,
                capture_output=True,
                check=False,
            )
        if proc.returncode != 0:
            raise PyCheckoutError(f'Failed to fetch: "{proc.stderr.decode()}"')

    def checkout(
        self,
        branch_name: str | None = None,
        copy_to_clipboard: bool = False,
    ) -> None:
        if not self._repository:
            raise PyCheckoutError('Cannot checkout to a branch without iniatialized repository')
        if not branch_name and self.use_tui is False:
            raise PyCheckoutError('Branch name must be provided for checkout if TUI mode is disabled')
        branch_name = branch_name if branch_name else self._get_branch_name_from_tui()
        local_branch_obj = cast(
            "Branch | None",
            self._repository.lookup_branch(
                branch_name,
                BranchType.LOCAL,
            )
        )
        if not local_branch_obj:
            self.fetch()
            remote_branch_obj = cast(
                "Branch | None",
                self._repository.lookup_branch(
                    f"origin/{branch_name}",
                    BranchType.REMOTE,
                )
            )
            if not remote_branch_obj:
                raise PyCheckoutError(f'Branch "{branch_name}" not found locally or remotely for the repository "{self.repository}"')
            target_commit = remote_branch_obj.peel(Commit)
            local_branch_obj = self._repository.branches.local.create(branch_name, target_commit)
            local_branch_obj.upstream = remote_branch_obj
        if copy_to_clipboard:
            self._copy_to_clipboard(to_copy=branch_name)
        self._repository.checkout(local_branch_obj)

    def delete_branch(
        self,
        branch_name: str | None = None,
        copy_to_clipboard: bool = False,
    ) -> None:
        if not self._repository:
            raise PyCheckoutError('Cannot delete branch without initialized repository')
        if not branch_name and self.use_tui is False:
            raise PyCheckoutError('Branch name must be provided for delete if TUI mode is disabled')
        branch_name = branch_name if branch_name else self._get_branch_name_from_tui()
        if branch_name == self.checked_out_branch:
            raise PyCheckoutError('Cannot delete branch from which the repository is currently checked out')
        branch_obj = cast(
            "Branch | None",
            self._repository.lookup_branch(
                branch_name,
                BranchType.LOCAL,
            )
        )
        if not branch_obj:
            raise PyCheckoutError(f'Branch "{branch_name}" was not found locally for the repository "{self.repository}"')
        elif copy_to_clipboard:
            self._copy_to_clipboard(to_copy=branch_name)
        branch_obj.delete()

def cli():
    import typer
    app = typer.Typer()
    @app.command()
    def main(
        branch_name: str | None = typer.Argument(
            default = None,
            help = "Branch to checkout to/delete",
        ),
        delete: Annotated[
            bool,
            typer.Option(
                "--delete",
                "-d",
                help = "If provided - selected branch will be deleted",
            )
        ] = False,
        copy_to_clipboard: Annotated[
            bool,
            typer.Option(
                "--copy-to-clipboard",
                "-c",
                help = "If provided - selected branch will be copied to clipboard",
            )
        ] = False,
    ):
        try:
            pychkt = PyCheckout(
                repo_path=Path.cwd(),
                use_tui=True,
            )
            if delete:
                pychkt.delete_branch(
                    branch_name=branch_name,
                    copy_to_clipboard=copy_to_clipboard,
                )
            else:
                pychkt.checkout(
                    branch_name=branch_name,
                    copy_to_clipboard=copy_to_clipboard,
                )
        except PyCheckoutError as exc:
            console = Console()
            console.print(f"[bold red]{exc}[/bold red]")
            sys.exit(1)
    app()


if __name__ == "__main__":
    cli()
