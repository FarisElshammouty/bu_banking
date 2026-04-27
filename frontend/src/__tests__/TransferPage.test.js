/**
 * TransferPage tests — the screen that moves real money. Covers: account
 * dropdown population, first-account default selection, successful submit,
 * and error surfacing from the server.
 */
import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import TransferPage from '../pages/TransferPage';

jest.mock('../services/api', () => ({
  bankingAPI: {
    getAccounts: jest.fn(),
    transfer: jest.fn(),
  },
}));

const mockNavigate = jest.fn();
jest.mock('react-router-dom', () => {
  const actual = jest.requireActual('react-router-dom');
  return { ...actual, useNavigate: () => mockNavigate };
});

const { bankingAPI } = require('../services/api');

const renderPage = () =>
  render(
    <MemoryRouter>
      <TransferPage />
    </MemoryRouter>
  );

beforeEach(() => {
  jest.clearAllMocks();
});

const mockAccounts = [
  {
    id: 'acc-1',
    account_number: '12345678',
    account_type: 'current',
    balance: '1000.50',
  },
  {
    id: 'acc-2',
    account_number: '87654321',
    account_type: 'savings',
    balance: '5000.00',
  },
];

describe('TransferPage', () => {
  test('loads accounts into the sender dropdown', async () => {
    bankingAPI.getAccounts.mockResolvedValueOnce({ data: { results: mockAccounts } });
    renderPage();

    await waitFor(() => {
      expect(screen.getByText(/CURRENT - 12345678/)).toBeInTheDocument();
      expect(screen.getByText(/SAVINGS - 87654321/)).toBeInTheDocument();
    });
  });

  test('surfaces the available balance for the selected account', async () => {
    bankingAPI.getAccounts.mockResolvedValueOnce({ data: { results: mockAccounts } });
    renderPage();
    await waitFor(() =>
      expect(screen.getByText(/available:/i)).toBeInTheDocument()
    );
    // The formatted GBP balance now appears in BOTH the dropdown options and
    // the "Available:" line below — there should be one occurrence per option
    // plus one for the available-balance display, all matching the same
    // first-account amount under the default selection.
    const matches = screen.getAllByText(/1,000\.50/);
    expect(matches.length).toBeGreaterThanOrEqual(2);
  });

  test('submits the transfer and navigates after a success', async () => {
    bankingAPI.getAccounts.mockResolvedValueOnce({ data: { results: mockAccounts } });
    bankingAPI.transfer.mockResolvedValue({
      data: { reference: 'TXN-abcd1234' },
    });

    renderPage();
    await screen.findByText(/CURRENT - 12345678/);

    await userEvent.type(screen.getByPlaceholderText('12345678'), '87654321');
    await userEvent.type(screen.getByPlaceholderText('12-34-56'), '20-00-00');
    await userEvent.type(screen.getByPlaceholderText('0.00'), '100.00');
    await userEvent.type(screen.getByPlaceholderText(/rent payment/i), 'Test');

    await userEvent.click(screen.getByRole('button', { name: /send transfer/i }));

    await waitFor(() => expect(bankingAPI.transfer).toHaveBeenCalled());
    const [body] = bankingAPI.transfer.mock.calls[0];
    // jsdom normalises `type=number` inputs (strips trailing zeros), so just
    // check every non-amount field and parse the amount numerically.
    expect(body.sender_account_id).toBe('acc-1');
    expect(body.receiver_account_number).toBe('87654321');
    expect(body.receiver_sort_code).toBe('20-00-00');
    expect(body.description).toBe('Test');
    expect(Number(body.amount)).toBe(100);

    await waitFor(() =>
      expect(screen.getByText(/transfer completed successfully/i)).toBeInTheDocument()
    );

    // Redirects after a 2s grace period — waitFor polls until the timer fires.
    await waitFor(
      () => expect(mockNavigate).toHaveBeenCalledWith('/transactions'),
      { timeout: 3000 }
    );
  });

  test('flattens and shows DRF field errors when the transfer is rejected', async () => {
    bankingAPI.getAccounts.mockResolvedValueOnce({ data: { results: mockAccounts } });
    bankingAPI.transfer.mockRejectedValueOnce({
      response: {
        data: {
          amount: ['Insufficient funds'],
          receiver_account_number: ['Account not found'],
        },
      },
    });

    renderPage();
    await screen.findByText(/CURRENT - 12345678/);

    await userEvent.type(screen.getByPlaceholderText('12345678'), '99999999');
    await userEvent.type(screen.getByPlaceholderText('12-34-56'), '20-00-00');
    await userEvent.type(screen.getByPlaceholderText('0.00'), '999999.00');
    fireEvent.click(screen.getByRole('button', { name: /send transfer/i }));

    await waitFor(() => {
      expect(screen.getByText(/insufficient funds/i)).toBeInTheDocument();
      expect(screen.getByText(/account not found/i)).toBeInTheDocument();
    });
  });

  test('uses a generic error when the response body is not a dict', async () => {
    bankingAPI.getAccounts.mockResolvedValueOnce({ data: { results: mockAccounts } });
    bankingAPI.transfer.mockRejectedValueOnce({
      response: { data: 'Server exploded' },
    });

    renderPage();
    await screen.findByText(/CURRENT - 12345678/);

    await userEvent.type(screen.getByPlaceholderText('12345678'), '99999999');
    await userEvent.type(screen.getByPlaceholderText('12-34-56'), '20-00-00');
    await userEvent.type(screen.getByPlaceholderText('0.00'), '1.00');
    fireEvent.click(screen.getByRole('button', { name: /send transfer/i }));

    await waitFor(() =>
      expect(screen.getByText(/transfer failed/i)).toBeInTheDocument()
    );
  });
});
