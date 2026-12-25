import { NextResponse } from 'next/server';
const CLIENT_ID = process.env.COPERNICUS_CLIENT_ID || '';
const CLIENT_SECRET = process.env.COPERNICUS_CLIENT_SECRET || '';
const TOKEN_URL = 'https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token';
const CATALOG_URL = 'https://sh.dataspace.copernicus.eu/api/v1/catalog/1.0.0/search';
async function getAccessToken() {
    const params = new URLSearchParams();
    params.append('grant_type', 'client_credentials');
    params.append('client_id', CLIENT_ID);
    params.append('client_secret', CLIENT_SECRET);
    const response = await fetch(TOKEN_URL, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/x-www-form-urlencoded',
        },
        body: params.toString(),
        next: { revalidate: 1500 } // Cache token for 25 mins
    });
    if (!response.ok) {
        throw new Error('Failed to get access token');
    }
    const data = await response.json();
    return data.access_token;
}
export async function GET() {
    try {
        const token = await getAccessToken();
        // Query for latest Sentinel-2 L2A images over Fuzuli, Azerbaijan
        const bbox = [46.7, 39.7, 46.8, 39.8];
        const pastMonthDate = new Date();
        pastMonthDate.setMonth(pastMonthDate.getMonth() - 1);
        const payload = {
            bbox,
            datetime: `${pastMonthDate.toISOString()}/..`,
            collections: ['sentinel-2-l2a'],
            limit: 5,
        };
        const searchResponse = await fetch(CATALOG_URL, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${token}`
            },
            body: JSON.stringify(payload)
        });
        if (!searchResponse.ok) {
            throw new Error('Failed to query catalog');
        }
        const data = await searchResponse.json();
        return NextResponse.json(data);
    }
    catch (error) {
        console.error(error);
        return NextResponse.json({ error: 'Failed to fetch satellite data' }, { status: 500 });
    }
}
