import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import ErrorBoundary from '../components/ErrorBoundary';

// A component that throws on demand. We control via a prop so we can
// re-render it with `shouldThrow={false}` after Try-again to verify
// recovery.
const Boom = ({ shouldThrow = true }) => {
  if (shouldThrow) throw new Error('kaboom');
  return <div>recovered</div>;
};

const Healthy = () => <div data-testid="healthy">all good</div>;

describe('ErrorBoundary', () => {
  // Silence the expected React error noise from the test output —
  // each render of <Boom> dumps the error to the console.
  let consoleErrorSpy;
  beforeEach(() => {
    consoleErrorSpy = jest.spyOn(console, 'error').mockImplementation(() => {});
    if (typeof window !== 'undefined') {
      delete window.__lastRequestId;
    }
  });
  afterEach(() => {
    consoleErrorSpy.mockRestore();
  });

  it('renders children when no error', () => {
    render(
      <ErrorBoundary>
        <Healthy />
      </ErrorBoundary>,
    );
    expect(screen.getByTestId('healthy')).toBeInTheDocument();
  });

  it('shows the fallback when a child throws', () => {
    render(
      <ErrorBoundary>
        <Boom />
      </ErrorBoundary>,
    );
    expect(screen.getByRole('alert')).toBeInTheDocument();
    expect(screen.getByText(/something went wrong/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /try again/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /reload page/i })).toBeInTheDocument();
  });

  it('surfaces the most recent X-Request-ID for support', () => {
    window.__lastRequestId = 'abc-trace-1234';
    render(
      <ErrorBoundary>
        <Boom />
      </ErrorBoundary>,
    );
    expect(screen.getByText('abc-trace-1234')).toBeInTheDocument();
  });

  it('omits the reference line when no request-id is known', () => {
    render(
      <ErrorBoundary>
        <Boom />
      </ErrorBoundary>,
    );
    expect(screen.queryByText(/share this reference/i)).not.toBeInTheDocument();
  });

  it('Try again resets state so a fixed child can re-render', () => {
    // Use a state-flipping wrapper so we control whether <Boom> still throws.
    let setShouldThrow;
    const Wrapper = () => {
      const [shouldThrow, setter] = React.useState(true);
      setShouldThrow = setter;
      return (
        <ErrorBoundary>
          <Boom shouldThrow={shouldThrow} />
        </ErrorBoundary>
      );
    };

    render(<Wrapper />);
    expect(screen.getByRole('alert')).toBeInTheDocument();

    // Pre-condition: stop the child from throwing on the next render.
    setShouldThrow(false);
    fireEvent.click(screen.getByRole('button', { name: /try again/i }));

    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.getByText('recovered')).toBeInTheDocument();
  });
});
