import {randomUUID} from 'node:crypto';
import {type APIResponse, expect, test} from '@playwright/test';

const apiBaseUrl = process.env.BASE_URL_API || 'http://127.0.0.1:8080';
const ordersUrl = `${apiBaseUrl}/api/v1/orders`;
const problemJson = 'application/problem+json';

async function expectProblem(response: APIResponse, status: number, error: {code: string; [key: string]: unknown}) {
    expect(response.status()).toBe(status);
    expect(response.headers()['content-type'].split(';')[0]).toBe(problemJson);
    expect(await response.json()).toMatchObject({
        type: expect.any(String),
        title: expect.any(String),
        status,
        instance: expect.any(String),
        ...error,
    });
}

test('api openapi endpoint is reachable', async ({request}) => {
    const response = await request.get(`${apiBaseUrl}/openapi/v1.json`);

    expect(response.ok()).toBeTruthy();
    const {paths, components} = await response.json();
    const {post} = paths['/api/v1/orders'];
    const {get} = paths['/api/v1/orders/{id}'];
    const {patch} = paths['/api/v1/orders/{id}/lines'];
    const ref = (name: string) => ({$ref: `#/components/schemas/${name}`});
    const problem = {properties: {status: expect.any(Object), title: expect.any(Object)}};
    const expectTypedProblem = (schema: unknown, ...names: string[]) => {
        expect(schema).toMatchObject({allOf: [problem, {anyOf: expect.arrayContaining(names.map(ref))}]});
        for (const name of names) {
            expect(components.schemas[name].properties.code.type).toBe('string');
        }
    };

    expect(post.responses['201'].content['application/json'].schema).toEqual(ref('OrderCreated'));
    expect(get.responses['200'].content['application/json'].schema).toEqual(ref('GetOrderResponse'));
    expect(patch.responses['204']).toBeDefined();
    for (const operation of [post, patch]) {
        expect(operation.requestBody.content['application/json'].schema).toEqual(ref('OrderLinesRequest'));
        const {responses} = operation;
        expectTypedProblem(responses['400'].content[problemJson].schema, 'MissingOrderLines', 'MissingOrderLine');
        expectTypedProblem(responses['422'].content[problemJson].schema,
            'InvalidProductId', 'InvalidQuantity', 'QuantityOverflow');
    }
    for (const operation of [get, patch]) {
        expectTypedProblem(operation.responses['404'].content[problemJson].schema, 'OrderNotFound');
    }
    for (const status of ['409', '412']) {
        expect(patch.responses[status].content[problemJson].schema).toMatchObject(problem);
    }
});

test('creates an order, replaces all lines and rejects a stale edit', async ({request}) => {
    const initial = [{productId: 7, quantity: 3}];
    const created = await request.post(ordersUrl, {data: {orderLines: initial}});
    expect(created.status()).toBe(201);
    const {orderId} = await created.json();
    expect(orderId).toMatch(/^[0-9a-f-]{36}$/i);
    expect(created.headers().location).toBe(`/api/v1/orders/${orderId}`);
    const resource = `${ordersUrl}/${orderId}`;

    const first = await request.get(resource);
    expect(first.status()).toBe(200);
    expect(await first.json()).toEqual({orderId, orderLines: initial});
    const originalTag = first.headers().etag;
    expect(originalTag).toMatch(/^"\d+"$/);
    expect(created.headers().etag).toBe(originalTag);

    const updated = [{productId: 9, quantity: 2}];
    const saved = await request.patch(`${resource}/lines`, {
        headers: {'If-Match': originalTag},
        data: {orderLines: updated},
    });
    expect(saved.status()).toBe(204);
    const currentTag = saved.headers().etag;
    expect(currentTag).toMatch(/^"\d+"$/);
    expect(currentTag).not.toBe(originalTag);

    const stale = await request.patch(`${resource}/lines`, {
        headers: {'If-Match': originalTag},
        data: {orderLines: []},
    });
    await expectProblem(stale, 412, {code: 'http.concurrency_conflict'});

    const current = await request.get(resource);
    expect(current.status()).toBe(200);
    expect(current.headers().etag).toBe(currentTag);
    expect(await current.json()).toEqual({orderId, orderLines: updated});

    const cleared = await request.patch(`${resource}/lines`, {
        headers: {'If-Match': currentTag},
        data: {orderLines: []},
    });
    expect(cleared.status()).toBe(204);
    expect(cleared.headers().etag).toMatch(/^"\d+"$/);
    expect(cleared.headers().etag).not.toBe(currentTag);
    const empty = await request.get(resource);
    expect(empty.status()).toBe(200);
    expect(empty.headers().etag).toBe(cleared.headers().etag);
    expect(await empty.json()).toEqual({orderId, orderLines: []});
});

test('returns typed problems for unknown orders', async ({request}) => {
    const orderId = randomUUID();
    const resource = `${ordersUrl}/${orderId}`;
    const missing = {code: 'orders.order_not_found', orderId};
    await expectProblem(await request.get(resource), 404, missing);
    await expectProblem(await request.patch(`${resource}/lines`, {data: {orderLines: []}}), 404, missing);
});

const rejectedOrders = [
    {data: {}, status: 400, error: {code: 'orders.missing_order_lines'}},
    {data: {orderLines: [null]}, status: 400, error: {code: 'orders.missing_order_line', index: 0}},
    {
        data: {orderLines: [{productId: -1, quantity: 3}]},
        status: 422,
        error: {code: 'orders.invalid_product_id', productId: -1},
    },
    {
        data: {orderLines: [{productId: 7, quantity: 3}, {productId: 7, quantity: 0}]},
        status: 422,
        error: {code: 'orders.invalid_quantity', productId: 7, quantity: 0},
    },
    {
        data: {orderLines: [{productId: 7, quantity: 2147483647}, {productId: 7, quantity: 1}]},
        status: 422,
        error: {code: 'orders.quantity_overflow', productId: 7, currentQuantity: 2147483647, additionalQuantity: 1},
    },
];

for (const {data, status, error} of rejectedOrders) {
    test(`returns ${status} for ${error.code}`, async ({request}) => {
        const response = await request.post(ordersUrl, {data});
        await expectProblem(response, status, error);
    });
}

test('frontend shell is reachable', async ({page}) => {
    const response = await page.goto('/');
    expect(response?.ok()).toBeTruthy();
    await expect(page.getByRole('heading', {name: 'Welcome to Your App'})).toBeVisible();

    const language = page.getByRole('combobox', {name: 'Change language'});
    await language.selectOption('fr');
    await expect(page.getByRole('heading', {name: 'Bienvenue dans votre application'})).toBeVisible();
    await language.selectOption('nl');
    await expect(page.getByRole('heading', {name: 'Welkom bij uw app'})).toBeVisible();

    const apiStatus = await page.evaluate(async (url) => (await fetch(`${url}/alive`)).status, apiBaseUrl);
    expect(apiStatus).toBe(200);

    // Exercise the configured browser route, including the same-origin proxy in a release.
    const missing = await page.evaluate(async (id) => {
        const {APP_API_URL} = (window as Window & {__APP_CONFIG__: {APP_API_URL: string}}).__APP_CONFIG__;
        const response = await fetch(`${APP_API_URL}/orders/${id}`);
        return {status: response.status, body: await response.json()};
    }, randomUUID());
    expect(missing).toMatchObject({status: 404, body: {code: 'orders.order_not_found'}});
});
