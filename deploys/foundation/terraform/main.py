"""Configure GitHub repositories."""

from helicopyter import Block, each, resource
from stacks.base import provide

repositories = {
    'airdjang': ('Airflow + Django', ['airflow', 'django', 'python']),
    'allowedflare': ('Intranet connectivity for Django and more', ['django', 'python']),
    'android-translation-layer': (
        'Fork of gitlab.com/android_translation_layer/android_translation_layer',
        ['android', 'java'],
    ),
    'art-standalone': (
        'Fork of gitlab.com/android_translation_layer/art_standalone',
        ['android', 'java'],
    ),
    'cxml': (
        'Markdown reference for **cXML (commerce eXtensible Markup Language)**',
        ['cxml', 'python', 'xml'],
    ),
    'django-plugin-field-day': ('Django plugin field day', ['django', 'python']),
    'helicopyter': ('Python-defined infrastructure', ['ansible', 'cdktf', 'python', 'terraform']),
    'mapmymates': ('Map contacts from address books', ['contacts', 'django', 'python']),
    'mapmymoney': ('Chart cash flow and map merchants from transactions', ['django', 'python']),
    'meek': ('Continuous cookiecutter featuring mise', ['cookiecutter', 'mise', 'python']),
    'qemu': ('Fork of gitlab.com/qemu-project/qemu', ['c', 'emulator']),
    'scheming': ('Cache and render public specification sources', []),
    'spamhammer': (
        'Easily trigger multiple responses to unsolicited email',
        ['django', 'email', 'python'],
    ),
    'styleforce': ('Autoformat the Rule of Three and more', ['autoformat', 'gritql', 'python']),
    'wellplated': ('Python Django models for liquid handling', ['django', 'python']),
}

provide('integrations/github', '>=6.6.0', owner='biobuddies')
resource.github_actions_organization_workflow_permissions('biobuddies')(
    can_approve_pull_request_reviews=True,
    default_workflow_permissions='write',
    organization_slug='biobuddies',
)

repository = resource.github_repository.this(
    for_each={
        name: {'description': description, 'topics': topics}
        for name, (description, topics) in repositories.items()
    },
    allow_auto_merge=True,
    allow_merge_commit=False,
    allow_rebase_merge=True,
    allow_squash_merge=True,
    allow_update_branch=True,
    delete_branch_on_merge=True,
    description=each.value.description,
    has_issues=True,
    has_projects=False,
    has_wiki=False,
    # Merge commits aren't expected but just in case
    merge_commit_message='PR_BODY',
    merge_commit_title='PR_TITLE',
    name=each.key,
    # This might be the most important setting: it copies the the body (top comment) of the
    # Pull Request (PR) on github.com into the git commit message. The default is to list
    # the commit titles which are often much less helpful:
    # "add feature; fix test; really fix test; satisfy linter"
    squash_merge_commit_message='PR_BODY',
    squash_merge_commit_title='PR_TITLE',
    topics=each.value.topics,
)
Block('import')(id='helicopyter', to=repository['helicopyter'])
Block('moved')(from_=resource.github_repository.measles, to=repository['meek'])
Block('removed')(
    from_=resource.github_repository.mapmymerchants, lifecycle=Block('lifecycle')(destroy=False)
)

resource.github_repository_ruleset.main(
    for_each=resource.github_repository.this,
    bypass_actors=Block('bypass_actors')(
        actor_id=1, actor_type='OrganizationAdmin', bypass_mode='always'
    ),
    conditions=Block('conditions')(
        ref_name=Block('ref_name')(exclude=[], include=['~DEFAULT_BRANCH'])
    ),
    enforcement='active',
    name='main',
    repository=each.value.name,
    rules=Block('rules')(
        deletion=True,
        non_fast_forward=True,
        pull_request=Block('pull_request')(
            dismiss_stale_reviews_on_push=False,
            required_approving_review_count=0,
            required_review_thread_resolution=False,
        ),
        required_linear_history=True,
    ),
    target='branch',
)
