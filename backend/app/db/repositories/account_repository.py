from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.models import AccountModel
from app.db.repositories.base_repository import BaseRepository
from app.models.account import AccountCreate, AccountUpdate


class AccountRepository(BaseRepository[AccountModel]):
    def __init__(self, session: AsyncSession):
        super().__init__(AccountModel, session)

    async def get_by_account_id(self, account_id: str) -> Optional[AccountModel]:
        stmt = select(AccountModel).where(AccountModel.account_id == account_id)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def upsert(self, data: AccountCreate) -> AccountModel:
        account = await self.get_by_account_id(data.account_id)
        if account is None:
            account = AccountModel(
                account_id=data.account_id,
                broker=data.broker,
                server=data.server,
                currency=data.currency,
                leverage=data.leverage,
                balance=data.balance,
                equity=data.equity,
                margin=data.margin,
                free_margin=data.free_margin,
                floating_profit=data.floating_profit,
            )
            self.session.add(account)
        else:
            account.broker = data.broker
            account.server = data.server
            account.currency = data.currency
            account.leverage = data.leverage
            account.balance = data.balance
            account.equity = data.equity
            account.margin = data.margin
            account.free_margin = data.free_margin
            account.floating_profit = data.floating_profit

        await self.session.flush()
        await self.session.refresh(account)
        return account
