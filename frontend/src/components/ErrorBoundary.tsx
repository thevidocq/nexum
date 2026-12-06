import { Component, type ReactNode } from "react";
import { reportClientError } from "../api/client";
import i18n from "../i18n";

/** One per page: a broken page does not blank the whole app, and the error reaches the server log. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: Error) {
    reportClientError("render", `${error.name}: ${error.message}`);
  }

  render() {
    if (this.state.failed) {
      return (
        <div className="alert error" role="alert">
          {i18n.t("errors.page_failed")}
        </div>
      );
    }
    return this.props.children;
  }
}
