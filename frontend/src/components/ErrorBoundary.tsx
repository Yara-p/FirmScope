import { Component, type ErrorInfo, type ReactNode } from "react";

// 阶段 8 错误兜底：某个 tab / 模块渲染出错时只替换这一块，不让整页白屏。resetKey 变化（换 tab / 换公司）时自动恢复。
type Props = { children: ReactNode; resetKey?: string; label?: string };
type State = { error: Error | null; key?: string };

export default class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null, key: this.props.resetKey };

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { error };
  }

  static getDerivedStateFromProps(props: Props, state: State): Partial<State> | null {
    return props.resetKey !== state.key ? { error: null, key: props.resetKey } : null;
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("页面渲染出错", error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div role="alert" className="space-y-2 rounded-lg border border-bad bg-bad-soft p-4 text-sm text-bad">
        <div className="font-medium">{this.props.label ?? "这部分"}显示出错</div>
        <div className="num text-xs">{this.state.error.message}</div>
        <button
          type="button"
          onClick={() => this.setState({ error: null })}
          className="rounded border border-bad px-2 py-0.5 text-xs hover:bg-card"
        >
          重试
        </button>
      </div>
    );
  }
}
