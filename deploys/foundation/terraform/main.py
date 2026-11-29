"""Configure GitHub repositories."""

from helicopyter import Block, resource
from stacks.base import provide

repositories = {
    'airdjang': ('Airflow + Django', ['airflow', 'django', 'python']),
    'allowedflare': ('Intranet connectivity for Django and more', ['django', 'python']),
    'cxml': (
        'Markdown reference for **cXML (commerce eXtensible Markup Language)**',
        ['cxml', 'python', 'xml'],
    ),
    'django-plugin-field-day': ('Django plugin field day', ['django', 'python']),
    'helicopyter': ('Python-defined infrastructure', ['ansible', 'cdktf', 'python', 'terraform']),
    'mapmymates': ('Map contacts from address books', ['django', 'python']),
    'mapmymerchants': ('Map merchants from card transactions', ['django', 'python']),
    'mapmymoney': ('Chart cash flow and map merchants from transactions', ['django', 'python']),
    'measles': ('Continuous cookiecutter featuring mise', ['cookiecutter', 'python']),
    'scheming': ('Cache and render public specification sources', []),
    'spamhammer': ('Easily trigger multiple responses to unsolicited email', ['django', 'python']),
    'styleforce': ('Autoformat the Rule of Three and more', ['autoformatting']),
    'wellplated': ('Python Django models for liquid handling', ['django', 'python']),
}

provide('integrations/github', '>=6.6.0', owner='biobuddies')
for name in ('cxml', 'scheming', 'spamhammer'):
    Block('import')(id=name, to=getattr(resource.github_repository, name))
resource.github_actions_organization_workflow_permissions('biobuddies')(
    can_approve_pull_request_reviews=True,
    default_workflow_permissions='write',
    organization_slug='biobuddies',
)

for name, (description, topics) in repositories.items():
    resource.github_repository(name)(
        allow_auto_merge=True,
        allow_merge_commit=False,
        allow_rebase_merge=True,
        allow_squash_merge=True,
        allow_update_branch=True,
        delete_branch_on_merge=True,
        description=description,
        has_issues=True,
        has_projects=False,
        has_wiki=False,
        # Merge commits aren't expected but just in case
        merge_commit_message='PR_BODY',
        merge_commit_title='PR_TITLE',
        name=name,
        # This might be the most important setting: it copies the the body (top comment) of the
        # Pull Request (PR) on github.com into the git commit message. The default is to list
        # the commit titles which are often much less helpful:
        # "add feature; fix test; really fix test; satisfy linter"
        squash_merge_commit_message='PR_BODY',
        squash_merge_commit_title='PR_TITLE',
        topics=topics,
    )
