import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App.jsx';
import Own from './Own.jsx';

class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, message: '' };
  }
  static getDerivedStateFromError(error) {
    return { hasError: true, message: error?.message || 'Render error' };
  }
  render() {
    if (this.state.hasError) {
      return (
        <div style={{ padding: '2rem', maxWidth: '720px', margin: '0 auto' }}>
          <h2>Fallback Renderer Active</h2>
          <p>{this.state.message}</p>
        </div>
      );
    }
    return this.props.children;
  }
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <ErrorBoundary>
      <Own><App /></Own>
    </ErrorBoundary>
  </React.StrictMode>
);
