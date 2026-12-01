import { Component } from "react";

/** Keeps a render-time bug from blanking the entire application. */
export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    console.error("Page render failed", error, info?.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="main-area">
        <div className="page-content">
          <div className="card" style={{ maxWidth: 720, margin: "40px auto" }}>
            <div className="card-body">
              <div className="empty-state">
                <div className="empty-state-icon">⚠️</div>
                <h3>This page could not be displayed</h3>
                <p>{this.state.error.message || "An unexpected error occurred."}</p>
                <p className="form-hint">Your saved data has not been changed.</p>
                <button className="btn btn-primary" onClick={() => window.location.reload()}>
                  Reload InvestIQ
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }
}
