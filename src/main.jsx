import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { inject } from '@vercel/analytics';
import App from './App.jsx';
import './styles.css';

// Visitor counts (Vercel Web Analytics: no cookies). Share links and verification codes are recorded
// without their secret part, and query strings are dropped.
inject({
  beforeSend: (event) => {
    const url = new URL(event.url);
    url.pathname = url.pathname
      .replace(/^\/shared\/[^/]+/, '/shared/[token]')
      .replace(/^\/verify\/[^/]+/, '/verify/[code]');
    url.search = '';
    return { ...event, url: url.toString() };
  },
});

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </React.StrictMode>,
);
