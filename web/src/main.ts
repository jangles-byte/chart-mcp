import { mount } from 'svelte';
import './app.css';
import App from './ui/App.svelte';
import { app } from './lib/app.svelte';
import { capture } from './lib/capture';
mount(App, { target: document.getElementById('app')! });
(window as any).chartCapture = (w: any) => capture(w).catch(e => ({ error: e.message }));
app.pull().then(() => { app.ready = true; (window as any).chartReady = true; app.listen(); }).catch(() => { app.offline = true; app.ready = true; });
