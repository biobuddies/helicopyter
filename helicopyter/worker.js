export default {
    async fetch(request, {ASSETS, PREFIX}) {
        const url = new URL(request.url)
        if (!PREFIX || url.pathname.startsWith(PREFIX + '/api/')) {
            return new Response('API placeholder')
        }
        if (!url.pathname.startsWith(PREFIX + '/')) {
            return new Response('Not Found', {status: 404})
        }
        url.pathname = url.pathname.slice(PREFIX.length)
        const response = await ASSETS.fetch(new Request(url, request))
        const location = response.headers.get('Location')
        if (!location) return response
        const target = new URL(location, url)
        if (target.origin !== url.origin) return response
        target.pathname = PREFIX + target.pathname
        const redirected = new Response(response.body, response)
        redirected.headers.set('Location', target.href)
        return redirected
    },
}
