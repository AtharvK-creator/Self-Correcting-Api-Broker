async (page) => {
  page.setDefaultTimeout(5000);
  const errors = [],
    writes = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.addInitScript(() => {
    window.confirm = () => true;
  });
  const review = {
    id: 'rev',
    status: 'PENDING',
    correlation_id: 'corr',
    path: '/orders',
    action: 'parameter_rename',
    method: 'PUT',
    source: 'DETERMINISTIC',
    policy: 'APPROVAL_REQUIRED',
    changes: [{ field: 'accountId', rename_to: 'account_id', value: 'CANARY' }],
    expires_at: new Date(Date.now() + 600000).toISOString(),
  };
  const api = { name: 'Orders', id: 'api', base_url: 'https://orders.example.org', is_active: true };
  const memory = {
    id: 'case',
    maturity: 'VALIDATED',
    confidence: 0.8,
    failure_signature: 'sig11',
    created_at: new Date().toISOString(),
    correction: { type: 'parameter_rename', changes: [{ field: 'test', value: 'CANARY' }] },
  };
  const policy = { id: 'p', action_type: 'parameter_rename', is_active: true, tier: 'AUTO_ELIGIBLE' };
  let role = 'ADMIN';
  await page.route('**/api/v1/**', async (route) => {
    const req = route.request(),
      path = new URL(req.url()).pathname.split('/api/v1/')[1];
    if (!['GET', 'OPTIONS'].includes(req.method())) writes.push(path);
    const data = {
      'auth/token': { access_token: 'local' },
      'auth/scopes': [
        { application: 'QA', environment: 'test', role, environment_id: 'qa', application_id: 'app' },
      ],
      apis: [api],
      'apis/api': api,
      'integrations/imports': [],
      'apis/api/endpoints': {
        items: [
          { id: 'e', method: 'PUT', path: '/orders/{id}', active: true, versions: ['1'], parameters: [] },
        ],
      },
      'broker/execute': writes.filter(path => path === 'broker/execute').length > 1
        ? { status: 'accepted', message: 'Waiting for an upstream receipt.', correlation_id: 'pending-ref',
            attempt_count: 1, response_body: 'CANARY' }
        : { status: 'approval_required', approval_id: 'rev', response_body: 'CANARY' },
      approvals: [review],
      'approvals/rev': review,
      'approvals/rev/approve': { status: 'APPROVED' },
      'approvals/rev/execute': {
        status: 'recovery_failed', reconciliation_required: true, attempt_count: 2, http_status: 200,
        message: 'Receipt did not match the contract.', correlation_id: 'uncertain-ref', response_body: 'CANARY',
      },
      policies: [policy],
      'failure-patterns': [{ id: 'pat', status: 'ACTIVE', path: '/orders' }],
      audit: [{ event_type: 'POLICY_CREATED', id: 'evt', detail: { raw: 'CANARY' } }],
      'recovery-memory': [memory],
      'recovery-memory/case': memory,
      'evaluation/runs': [
        { id: 'r', results: { mode: 'offline_simulation', summary: { fixture_recoveries: 3 } } },
      ],
      'graph/executions': {
        items: [
          {
            request_id: 'req',
            correlation_id: 'corr',
            created_at: new Date().toISOString(),
            method: 'PUT',
          },
        ],
      },
      'requests/req': { correlation_id: 'corr' },
      'recovery/rec': { correlation_id: 'corr' },
      'graph/executions/corr': {
        requests: [{ id: 'req', method: 'PUT', number: 1, status: 400 }],
        attempt: { id: 'rec', outcome: 'SUCCESS' },
        candidates: [],
        audit: [],
      },
      'analytics/operations': {
        originals: 2,
        first_success: 1,
        first_failed: 1,
        dispatches: 3,
        escalated: 0,
        recoveries: 1,
        resolved: 1,
        recovered: 1,
        deterministic: 1,
        model_selected: 0,
        reviews: 0,
        unsafe: 0,
        rejected: 0,
        pending: 0,
      },
      'graph/overview': { clusters: [] },
      'graph/search': [],
      settings: { confidence_threshold: 0.65 },
    }[path];
    await route.fulfill({
      json: data || {},
      headers: {
        'Access-Control-Allow-Origin': '*',
        'Access-Control-Allow-Headers': '*',
        'Access-Control-Allow-Methods': 'GET,POST,PATCH,DELETE,OPTIONS',
      },
    });
  });
  await page.route('**/health', (r) =>
    r.fulfill({
      json: { status: 'ok', version: 'test', uptime_seconds: 10 },
      headers: { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': '*' },
    }),
  );
  await page.goto('http://127.0.0.1:39219/policies');
  const snapshot = () => page.locator('body').ariaSnapshot();
  const button = (name) => page.getByRole('button', { name, exact: true }).click();
  const link = (name) => page.getByRole('link', { name, exact: true }).first().click();
  const see = async (name) => {
    await page.getByText(name, { exact: false }).first().waitFor();
    if ((await snapshot()).includes('CANARY')) throw Error('unsafe display');
  };
  const login = async () => {
    await snapshot();
    await page.getByLabel('Username').fill('QA');
    await page.getByLabel('Password').fill('mock-user');
    await button('Sign in');
    await see('parameter_rename');
  };
  await login();
  await page.getByLabel('New action').fill('retry_after');
  await button('Create policy');
  await see('Saved.');
  await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('policies/p') && r.request().method() === 'DELETE'),
    button('Deactivate'),
  ]);
  await link('Patterns');
  await see('Select source');
  await button('Select source');
  await page.getByLabel('Header name').fill('X-Test');
  await button('Split');
  await see('Saved.');
  await link('APIs');
  await link('Orders');
  await link('Open in broker');
  await see('Execute through broker');
  await page.locator('input[value="/orders/{id}"]').waitFor();
  await button('Execute through broker');
  await see('Fill in the endpoint');
  await page.getByLabel('Endpoint path').fill('/orders/42');
  await button('Execute through broker');
  await see('Send approved correction');
  await link('Approvals');
  await button('Inspect corr');
  await see('account_id');
  await button('Approve correction');
  await see('Approved.');
  await link('Broker');
  await page.getByLabel('Endpoint path').fill('/orders/42');
  await page.getByPlaceholder('Leave blank for an original request').fill('rev');
  await button('Send approved correction');
  await see('Receipt did not match the contract.');
  await see('uncertain-ref');
  await see('Do not resubmit');
  const reconciliation = page.getByRole('link', { name: 'Open reconciliation' });
  if (await reconciliation.getAttribute('href') !== '/operations') throw Error('wrong reconciliation link');
  if (!await page.getByRole('button', {name: 'Send approved correction'}).isDisabled()) throw Error('replay');
  await button('Start a separate request');
  await button('Execute through broker');
  await see('Waiting for an upstream receipt.');
  await see('pending-ref');
  await see('Do not resubmit');
  await link('Memory');
  await link('sig11');
  await see('Retire case');
  await button('Retire case');
  await see('Saved.');
  await link('Evaluation');
  await see('fixture recoveries');
  await link('Requests');
  await see('View flow');
  await page.locator('a[href="/requests/req"]').click();
  await link('Recovery detail');
  await see('Recovery detail');
  await link('View audit trail');
  await see('POLICY_CREATED');
  await link('Settings');
  await see('65%');
  await link('Overview');
  await see('50.0%');
  await page.setViewportSize({ width: 390, height: 844 });
  await link('Policies');
  await see('Create policy');
  if (await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth))
    throw Error('mobile overflow');
  await button('Sign out');
  role = 'VIEWER';
  await login();
  if (/Create policy|Deactivate|link "Patterns"|link "Broker"/.test(await snapshot()))
    throw Error('viewer permissions');
  if (errors.length) throw Error(errors.join());
  if (
    ![
      'policies',
      'policies/p',
      'failure-patterns/pat/split',
      'broker/execute',
      'approvals/rev/approve',
      'recovery-memory/case/deprecate',
    ].every((p) => writes.includes(p))
  )
    throw Error('missing action');
  return writes;
}
