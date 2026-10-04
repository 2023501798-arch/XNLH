#!/usr/bin/env python3
"""
Hyperliquid Agent 钱包开通与链上授权辅助工具
==========================================
负责在本地生成并管理 Agent 交易私钥（最高等级冷热隔离体系）。

安全铁律:
  1. 你的主资产钱包 (Master Address，如小狐狸/硬件钱包) 私钥绝对不要输入！
  2. 本工具仅生成零资产的 Agent 专用交易密钥 (仅具备开平仓签名权，链上物理无提现权限)。
  3. 生成后，前往 Hyperliquid 网页端点击 "API" -> "Add API Agent" 填入 Agent 地址即可完成链上绑定。
"""

import os
import sys
import argparse
from typing import Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from eth_account import Account
from hyperliquid.info import Info
from hyperliquid.utils.constants import TESTNET_API_URL, MAINNET_API_URL


def generate_agent_keypair():
    """生成全新的高强度以太坊密钥对作为 Agent"""
    acc = Account.create()
    return acc.address, acc.key.hex()


def check_agent_status(master_address: str, agent_address: str, testnet: bool = True):
    """向 Hyperliquid 查询主账户与 Agent 授权状态"""
    base_url = TESTNET_API_URL if testnet else MAINNET_API_URL
    net_label = "Testnet (测试网)" if testnet else "Mainnet (主网)"
    print(f"\n>>> 正在连接 Hyperliquid {net_label} 查询账户状态...")
    print(f"    Master 钱包地址: {master_address}")
    print(f"    Agent 交易地址:  {agent_address}")

    try:
        info = Info(base_url=base_url, skip_ws=True)
        user_state = info.user_state(master_address)
        if not user_state or not isinstance(user_state, dict):
            print(f"  ❌ 未能获取到账户状态，请检查 Master 地址是否在 Hyperliquid 上激活/入金。")
            return False

        margin_summary = user_state.get('marginSummary', {})
        account_val = float(margin_summary.get('accountValue', 0.0))
        withdrawable = float(user_state.get('withdrawable', 0.0))
        positions = user_state.get('assetPositions', [])

        print(f"\n  ✅ 账户网络连通成功！")
        print(f"  • 账户总权益 (accountValue): ${account_val:,.2f} USD")
        print(f"  • 可用余额 (withdrawable):   ${withdrawable:,.2f} USD")
        print(f"  • 当前活跃仓位数:             {len(positions)} 个")

        if account_val <= 0:
            if testnet:
                print(f"\n  💡 提示: 测试网账户余额为 $0.00，可在 https://app.hyperliquid-testnet.xyz 页面领取测试网资金。")
            else:
                print(f"\n  ⚠️ 提示: 主网账户余额为 $0.00，请先存入 USDC。")
        return True

    except Exception as e:
        print(f"  ❌ 查询发生异常: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(description="Hyperliquid Agent 钱包开通与体检工具")
    parser.add_argument("--new", action="store_true", help="生成全新的 Agent 钱包私钥")
    parser.add_argument("--master", type=str, default="", help="指定 Master 主资产钱包公钥地址 (0x...)")
    parser.add_argument("--mainnet", action="store_true", help="查询主网 (默认查询测试网 Testnet)")
    args = parser.parse_args()

    testnet = not args.mainnet
    net_name = "TESTNET" if testnet else "MAINNET"

    print("=" * 70)
    print(f"  Hyperliquid 工业级冷热隔离 Agent 钱包开通助手 [{net_name}]")
    print("=" * 70)

    # 1. 检查环境变量或生成新 Key
    env_agent_key = os.getenv("HL_AGENT_PRIVATE_KEY", "")
    master_addr = args.master or os.getenv("HL_MASTER_ADDRESS", "")

    if args.new or not env_agent_key:
        agent_addr, agent_key = generate_agent_keypair()
        print("\n✨ 成功生成专属 Agent 交易钱包:")
        print(f"  • Agent 公钥地址 (填入网页端授权): {agent_addr}")
        print(f"  • Agent 私钥 (配置在环境变量中):   {agent_key}")
        print("\n" + "-" * 70)
        print("  【3 步完成链上无感授权指引】:")
        if testnet:
            print("  1. 浏览器打开 Hyperliquid 测试网: https://app.hyperliquid-testnet.xyz")
        else:
            print("  1. 浏览器打开 Hyperliquid 官网:   https://app.hyperliquid.xyz")
        print("  2. 点击右上角连接你的主钱包 (Master)，在设置/API 页面点击 [Add API Agent] / [授权代理]");
        print(f"  3. 将 Agent 公钥地址复制粘贴进去，点击链上签名授权: \n     {agent_addr}")
        print("-" * 70)
        print("\n  配置建议: 可将以下配置写入本地 `.env` 或 `.env.hl.testnet`:\n")
        print(f"  export HL_AGENT_PRIVATE_KEY=\"{agent_key}\"")
        if master_addr:
            print(f"  export HL_MASTER_ADDRESS=\"{master_addr}\"")
        else:
            print("  export HL_MASTER_ADDRESS=\"0x<你的主钱包地址>\"")
        print(f"  export HL_TESTNET=\"{'true' if testnet else 'false'}\"")
        print("=" * 70)
        return

    # 若已有 key，解析并体检
    acc = Account.from_key(env_agent_key)
    print(f"\n🔍 读取到当前环境已配置的 Agent 地址: {acc.address}")

    if master_addr:
        check_agent_status(master_addr, acc.address, testnet=testnet)
    else:
        print("\n💡 未指定 Master 地址。可通过 `--master 0x...` 运行状态体检。")
    print("=" * 70)


if __name__ == "__main__":
    main()
